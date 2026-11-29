#!/usr/bin/env python3
"""
hailo_chat.py - Minimal CLI + reusable client for hailo-ollama on a
Raspberry Pi 5 with AI HAT+ 2 (Hailo-10H).

Standard library only (no pip install needed).

Usage:
    python3 hailo_chat.py --list
    python3 hailo_chat.py --pull qwen2.5-instruct:1.5b
    python3 hailo_chat.py "Tell me a Christmas joke"
    python3 hailo_chat.py                      # interactive chat
    python3 hailo_chat.py -m qwen2:1.5b -s "You are a festive tree." --stats

Reuse from other code:
    from hailo_chat import HailoClient
    client = HailoClient()
    for chunk in client.chat_stream([{"role": "user", "content": "Hi"}]):
        print(chunk, end="", flush=True)
"""

from __future__ import annotations

import argparse
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Iterator, Optional

DEFAULT_HOST = "http://localhost:8000"
DEFAULT_MODEL = "qwen2:1.5b"  # smallest/fastest in the Hailo zoo; good for the voice tree
DEFAULT_TIMEOUT = 300  # seconds; first request after start can be slow while the model loads


class HailoError(RuntimeError):
    """Raised when the hailo-ollama server can't be reached or returns an error."""


# --------------------------------------------------------------------------- #
# Low-level HTTP helpers
# --------------------------------------------------------------------------- #

def _request(url: str, payload: Optional[dict] = None, timeout: float = DEFAULT_TIMEOUT):
    """Open a GET (payload=None) or JSON POST request and return the response object."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data else {},
        method="POST" if data else "GET",
    )
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        raise HailoError(f"HTTP {e.code} from {url}: {body}") from e
    except urllib.error.URLError as e:
        raise HailoError(
            f"Can't reach {url} ({e.reason}). Is `hailo-ollama` running?"
        ) from e


def _is_final(obj: dict) -> bool:
    """True for the last message of a stream: chat ("done") or pull ("success")."""
    return bool(obj.get("done")) or obj.get("status") == "success"


def _iter_json_lines(resp) -> Iterator[dict]:
    """
    Yield one JSON object per line from a streaming (NDJSON) response.

    Raises HailoError if the stream ends before its final message, so a
    dropped connection is never mistaken for a completed reply or download.
    """
    finished = False
    with resp:
        while True:
            try:
                raw = resp.readline()
            except http.client.IncompleteRead:
                # hailo-ollama sometimes closes a chunked stream without the
                # terminating chunk. That's harmless once the final message
                # has arrived; before that it means the connection dropped.
                raw = b""
            if not raw:
                if not finished:
                    raise HailoError("Stream ended early (connection dropped?)")
                return
            line = raw.decode("utf-8").strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue  # skip partial / non-JSON lines
            if "error" in obj:
                raise HailoError(str(obj["error"]))
            finished = finished or _is_final(obj)
            yield obj


# --------------------------------------------------------------------------- #
# Reusable client
# --------------------------------------------------------------------------- #

@dataclass
class HailoClient:
    host: str = DEFAULT_HOST
    model: str = DEFAULT_MODEL
    timeout: float = DEFAULT_TIMEOUT
    last_stats: dict = field(default_factory=dict)

    def _url(self, path: str) -> str:
        return self.host.rstrip("/") + path

    # -- model management -------------------------------------------------- #

    def list_models(self) -> list[str]:
        """Models available for the Hailo-10H (from the Hailo model zoo)."""
        with _request(self._url("/hailo/v1/list"), timeout=self.timeout) as resp:
            return json.load(resp).get("models", [])

    def pull_model(self, model: Optional[str] = None, timeout: Optional[float] = None) -> Iterator[dict]:
        """
        Download a model; yields progress dicts from the server.

        hailo-ollama can go silent for many minutes while it downloads a
        multi-GB .hef, so by default there is no read timeout (timeout=None).
        """
        payload = {"model": model or self.model, "stream": True}
        yield from _iter_json_lines(_request(self._url("/api/pull"), payload, timeout))

    # -- chat -------------------------------------------------------------- #

    def chat_stream(
        self,
        messages: list[dict],
        model: Optional[str] = None,
        options: Optional[dict] = None,
        keep_alive: Optional[object] = None,
    ) -> Iterator[str]:
        """
        Send a chat and yield response text chunks as they arrive.
        After the generator finishes, timing info is in self.last_stats.

        keep_alive=0 unloads the model from the Hailo once the reply is done,
        freeing the device for other models (e.g. camera object detection).
        """
        payload = {"model": model or self.model, "messages": messages, "stream": True}
        if options:
            payload["options"] = options
        if keep_alive is not None:
            payload["keep_alive"] = keep_alive

        start = time.perf_counter()
        first_token_at = None
        n_chunks = 0
        self.last_stats = {}

        for obj in _iter_json_lines(_request(self._url("/api/chat"), payload, self.timeout)):
            # Ollama chat format; fall back to /api/generate-style "response"
            text = (obj.get("message") or {}).get("content") or obj.get("response") or ""
            if text:
                if first_token_at is None:
                    first_token_at = time.perf_counter()
                n_chunks += 1
                yield text
            if obj.get("done"):
                self.last_stats = obj
                break

        end = time.perf_counter()
        self.last_stats.update(
            wall_s=end - start,
            ttft_s=(first_token_at - start) if first_token_at else None,
            chunks=n_chunks,
        )

    def chat(self, messages: list[dict], **kwargs) -> str:
        """Non-streaming convenience wrapper: returns the full reply."""
        return "".join(self.chat_stream(messages, **kwargs))

    def ask(self, prompt: str, system: Optional[str] = None, **kwargs) -> str:
        """One-shot question -> full answer string."""
        return self.chat(build_messages(prompt, system), **kwargs)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def build_messages(prompt: str, system: Optional[str] = None,
                   history: Optional[list[dict]] = None) -> list[dict]:
    """Assemble an Ollama-style messages list."""
    msgs: list[dict] = []
    if system:
        msgs.append({"role": "system", "content": system})
    if history:
        msgs.extend(history)
    msgs.append({"role": "user", "content": prompt})
    return msgs


def format_stats(stats: dict) -> str:
    """Human-readable timing summary. Uses server counters if provided."""
    parts = []
    if stats.get("ttft_s") is not None:
        parts.append(f"first token {stats['ttft_s']:.2f}s")
    parts.append(f"total {stats.get('wall_s', 0):.2f}s")
    # Ollama reports eval_count (tokens) and eval_duration (ns)
    if stats.get("eval_count") and stats.get("eval_duration"):
        tps = stats["eval_count"] / (stats["eval_duration"] / 1e9)
        parts.append(f"{stats['eval_count']} tokens @ {tps:.1f} tok/s")
    else:
        parts.append(f"{stats.get('chunks', 0)} chunks")
    return " | ".join(parts)


def stream_to_stdout(client: HailoClient, messages: list[dict], show_stats: bool) -> str:
    """Print a streamed reply as it arrives; return the full text."""
    reply = []
    for chunk in client.chat_stream(messages):
        print(chunk, end="", flush=True)
        reply.append(chunk)
    print()
    if show_stats:
        print(f"[{format_stats(client.last_stats)}]", file=sys.stderr)
    return "".join(reply)


def interactive(client: HailoClient, system: Optional[str], show_stats: bool) -> None:
    """Simple REPL that keeps conversation history."""
    history: list[dict] = []
    print(f"Chatting with {client.model} at {client.host}")
    print("Commands: /reset  /model <name>  /quit\n")
    while True:
        try:
            prompt = input(">>> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not prompt:
            continue
        if prompt in ("/quit", "/exit"):
            return
        if prompt == "/reset":
            history.clear()
            print("(history cleared)")
            continue
        if prompt.startswith("/model"):
            name = prompt.partition(" ")[2].strip()
            if name:
                client.model = name
                history.clear()
            print(f"(model: {client.model})")
            continue

        messages = build_messages(prompt, system, history)
        try:
            reply = stream_to_stdout(client, messages, show_stats)
        except KeyboardInterrupt:
            print("\n(interrupted)")
            continue
        except HailoError as e:
            print(f"Error: {e}", file=sys.stderr)
            continue
        except TimeoutError:
            print(f"\nError: no response within {client.timeout:.0f}s", file=sys.stderr)
            continue
        history += [{"role": "user", "content": prompt},
                    {"role": "assistant", "content": reply}]


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Chat with an LLM on the Hailo-10H via hailo-ollama.")
    p.add_argument("prompt", nargs="*", help="Prompt text (omit for interactive mode; '-' reads stdin)")
    p.add_argument("-m", "--model", default=DEFAULT_MODEL, help=f"Model name (default: {DEFAULT_MODEL})")
    p.add_argument("-H", "--host", default=DEFAULT_HOST, help=f"Server URL (default: {DEFAULT_HOST})")
    p.add_argument("-s", "--system", help="Optional system prompt")
    p.add_argument("--list", action="store_true", help="List available models and exit")
    p.add_argument("--pull", metavar="MODEL", help="Download a model and exit")
    p.add_argument("--stats", action="store_true", help="Print timing / tokens-per-second to stderr")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="Read timeout in seconds for chat/list (not used by --pull)")
    return p.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    client = HailoClient(host=args.host, model=args.model, timeout=args.timeout)

    try:
        if args.list:
            for name in client.list_models():
                print(name)
            return 0

        if args.pull:
            status = ""
            for update in client.pull_model(args.pull):
                status = update.get("status", "")
                done, total = update.get("completed"), update.get("total")
                pct = f" {100 * done / total:.0f}%" if done and total else ""
                print(f"\r{status}{pct}".ljust(60), end="", flush=True)
            print()
            if status != "success":
                raise HailoError(f"Pull did not complete (last status: {status!r})")
            print("Done.")
            return 0

        if args.prompt:
            prompt = sys.stdin.read() if args.prompt == ["-"] else " ".join(args.prompt)
            stream_to_stdout(client, build_messages(prompt, args.system), args.stats)
        else:
            interactive(client, args.system, args.stats)
        return 0

    except HailoError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except TimeoutError:
        print(f"\nError: no response from {args.host} within {args.timeout:.0f}s "
              "(try a larger --timeout)", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
        return 130


if __name__ == "__main__":
    sys.exit(main())
