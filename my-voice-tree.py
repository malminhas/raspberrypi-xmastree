#!/usr/bin/env python
# -*- coding: utf-8 -*-
#
# my-voice-tree.py
# ----------------
# (c) 2021 Mal Minhas, <mal@malm.co.uk>
# (c) 2025 Mal Minhas, <mal@malm.co.uk>
#
# my-voice-tree.py
# ----------------
# Voice controlled RGB Xmas tree from Pi Hut using AWS Transcribe.
# Builds on my-tree.py by adding voice support using AWS.
# Uttering "Christmas tree red" will make the Christmas tree flash red.
# Uttering "Christmas tree green" will make it flash green.
# Uttering "Christmas tree disco" will make it phase different disco hues.
# Uttering "Christmas tree phase" will make it phase with synced hue.
#
# Installation:
# -------------
# See accompanying readme for full details on how to setup both the
# RGB Xmas tree as well as AWS Transcribe and Polly functionality on
# a Raspberry Pi 4.
#
# Implementation:
# --------------
# Cooperative multitasking using Python asyncio to interleave between
# micStream and RGBXmasTree LEDs.
#
# History:
# -------
# 27.11.21    v0.1    First cut
# 28.11.21    v0.2    Voice control tested and working on Raspberry Pi
# 28.11.21    v0.3    Added support for wait looping on network
# 28.11.21    v0.4    Added basic support for playing back mp3 and using Polly
#

import re
import os
import sys
import vlc # type: ignore
import time
import boto3 # AWS Transcribe and Polly # type: ignore
import awscrt # type: ignore
import asyncio
import queue
import threading
import sounddevice # type: ignore
import numpy as np
from boto3 import Session # type: ignore
from botocore.exceptions import BotoCoreError, ClientError # type: ignore
from contextlib import closing
from asyncio.subprocess import PIPE
from amazon_transcribe.client import TranscribeStreamingClient # type: ignore
from amazon_transcribe.handlers import TranscriptResultStreamHandler # type: ignore
from amazon_transcribe.model import TranscriptEvent # type: ignore
from tree import RGBXmasTree
from colorzero import Color, Hue
from time import sleep
from random import random

# Create an instance of an RGBXmasTree
TREE = RGBXmasTree(brightness=0.3)
# LED number for star at the top of the tree
STAR = 3
TREE_LED_SET = [list(range(25)[::3]), list(range(25)[1::3]), list(range(25)[2::3])]
LAST_STATE = 'disco'
PLAYING = False
STATE = 'disco'
TEXT = 'Hello everyone this is your Christmas Tree talking'
AUDIO = ''
SUPPORTED_COLORS = ['red','green','blue','yellow','orange','purple',
                    'white','pink','black','brown','disco','phase']

# Global reference to audio input queue for clearing on successful matches
audio_input_queue = None

def clear_audio_queue():
    """Clear accumulated audio chunks from the queue to reduce latency."""
    global audio_input_queue
    if audio_input_queue is not None:
        cleared = 0
        while not audio_input_queue.empty():
            try:
                audio_input_queue.get_nowait()
                cleared += 1
            except Exception:
                break
        if cleared > 0:
            print(f"Cleared {cleared} old audio chunks from queue")

async def micStream():
    # Wraps raw input stream for mic forwarding blocks to asyncio.Queue
    # Use unbounded queue - AWS Transcribe needs continuous audio without gaps
    # Queue size is monitored and cleared when too large or on successful matches
    global audio_input_queue
    loop = asyncio.get_event_loop()
    input_queue = asyncio.Queue()  # Unbounded to maintain audio continuity
    audio_input_queue = input_queue  # Store globally for clearing
    
    # Log available audio devices and select appropriate device
    devices = sounddevice.query_devices()
    default_input = sounddevice.default.device[0]
    
    selected_device_idx = None
    for i, device in enumerate(devices):
        # Try to auto-select ReSpeaker or USB devices
        device_name_lower = device['name'].lower()
        if ('respeaker' in device_name_lower or 'usb' in device_name_lower) and device['max_input_channels'] > 0:
            if selected_device_idx is None:
                selected_device_idx = i
    
    if selected_device_idx is None:
        selected_device_idx = default_input
    
    selected_device = devices[selected_device_idx]
    print(f"Using audio device: [{selected_device_idx}] {selected_device['name']}")
    
    # Track audio chunks and levels
    audio_chunk_count = 0
    last_log_time = time.time()
    last_queue_warning_time = time.time()
    
    # Noise monitoring: track background noise levels
    # Typical speech levels: 200-1000, background noise: 50-150
    # Your current levels are 120-135, suggesting constant background noise
    NOISE_MONITOR_THRESHOLD = 150.0  # Below this is likely background noise
    chunks_below_threshold = [0]  # Use list to allow modification in nested function
    chunks_above_threshold = [0]
    last_noise_warning_ratio = [0]  # Track last warning to avoid repetition
    
    def callback(indata, frame_count, time_info, status):
        nonlocal audio_chunk_count, last_log_time, last_queue_warning_time
        audio_chunk_count += 1
        current_time = time.time()
        
        # Calculate audio level
        if len(indata) > 0:
            audio_level = np.abs(indata).mean()
        else:
            audio_level = 0
        
        # Track noise levels (but still send all audio to AWS)
        if audio_level < NOISE_MONITOR_THRESHOLD:
            chunks_below_threshold[0] += 1
        else:
            chunks_above_threshold[0] += 1
        
        # Log every 10 seconds with noise statistics (reduced frequency)
        if current_time - last_log_time >= 10.0:
            noise_ratio = (chunks_below_threshold[0] / audio_chunk_count * 100) if audio_chunk_count > 0 else 0
            # Only show noise warning if ratio changed significantly or is first time
            if noise_ratio > 80 and abs(noise_ratio - last_noise_warning_ratio[0]) > 5:
                print(f"WARNING: High background noise ({noise_ratio:.0f}% of audio). Consider adjusting microphone position.")
                last_noise_warning_ratio[0] = noise_ratio
            last_log_time = current_time
        
        # Log status if there are any issues
        if status:
            print(f"Audio stream status: {status}")
        
        # Always send audio to AWS (don't filter - AWS handles noise reduction)
        # Use unbounded queue to maintain audio continuity for AWS Transcribe
        loop.call_soon_threadsafe(input_queue.put_nowait, (bytes(indata), status))
        
        # Monitor queue size and clear if it gets too large (indicates writeChunks can't keep up)
        def check_and_clear_queue():
            nonlocal last_queue_warning_time
            queue_size = input_queue.qsize()
            # Clear more aggressively - at 50 chunks instead of 100
            if queue_size > 50:
                if current_time - last_queue_warning_time >= 5.0:
                    print(f"WARNING: Audio queue size is {queue_size} chunks. Clearing old chunks to reduce latency.")
                    last_queue_warning_time = current_time
                # Clear the queue when it gets too large
                clear_audio_queue()
        
        loop.call_soon_threadsafe(check_and_clear_queue)

    # audio stream params should mate the audio formats for the source language being used per:
    # https://docs.aws.amazon.com/transcribe/latest/dg/streaming.html
    stream = sounddevice.RawInputStream(
        channels = 1,
        samplerate = 16000,
        callback = callback,
        blocksize = 1024*2,
        dtype = "int16",
        device = selected_device_idx,
    )
    
    # Initiate the audio stream and async yield the audio chunks when they become available
    with stream:
        while True:
            indata, status = await input_queue.get()
            yield indata, status

async def writeChunks(stream):
    chunk_count = 0
    last_log_time = time.time()
    # Connect raw audio chunks generator from mic and pass along to transcription stream
    try:
        async for chunk, status in micStream():
            chunk_count += 1
            current_time = time.time()
            
            # Log every 30 seconds to show chunks are being sent (reduced frequency)
            if current_time - last_log_time >= 30.0:
                print(f"Sent {chunk_count} audio chunks to AWS Transcribe")
                last_log_time = current_time
            
            if status:
                print(f"Audio status warning: {status}")
            
            await stream.input_stream.send_audio_event(audio_chunk=chunk)
        await stream.input_stream.end_stream()
    except Exception as e:
        print(f"ERROR - {type(e).__name__}: {e}")
        raise

class TranscribeEventHandler(TranscriptResultStreamHandler):
    async def handle_transcript_event(self, transcript_event: TranscriptEvent):
        # Handle text transcriptions
        xmasTree = re.compile(r'(christmas tree)(\.|\,|s)?\s+(\w+)(.*)')
        results = transcript_event.transcript.results
        for result in results:
            # Check if this is a partial or final result
            # AWS Transcribe partial results don't have result_end_time set
            # Try multiple methods to detect partial results
            is_partial = True  # Default to partial for low latency
            if hasattr(result, 'is_partial'):
                is_partial = result.is_partial
            elif hasattr(result, 'result_end_time'):
                # If result_end_time exists and is not None, it's a final result
                is_partial = result.result_end_time is None
            # If we can't determine, default to partial (process early for low latency)
            result_type = "partial" if is_partial else "FINAL"
            
            for i,alt in enumerate(result.alternatives):
                global STATE, LAST_STATE, TEXT, AUDIO
                text = alt.transcript.lower()
                print(f"'{alt.transcript}' [{result_type}]")
                xres = re.match(xmasTree,text)
                def switchState(new_state):
                    global STATE, LAST_STATE
                    if STATE == new_state:
                        print(f"Already in state '{STATE}' - skipping")
                    else:
                        LAST_STATE = STATE
                        STATE = new_state
                        print(f"→ State changed to: {new_state}")
                if xres:
                    command = xres[3].lower()
                    print(f"MATCH: '{xres[0]}' → command: '{command}' [{result_type}]")
                    
                    # Process partial results if they contain complete commands to reduce latency
                    # Only process final results for 'generate' command to ensure we have the full text
                    if command == 'generate' and is_partial:
                        # Skip partial results for generate command
                        continue
                    
                    if command in SUPPORTED_COLORS:
                        switchState(command)
                        if STATE in ['disco']:
                            initXmasTree(darkMode=False)
                        # Clear queue on successful match to reduce latency (for both partial and final)
                        clear_audio_queue()
                        # For partial results, process immediately and continue (may get duplicates but that's OK)
                        # For final results, break after processing
                        if not is_partial:
                            break
                    elif command in ['speak','talk','talked']:
                        AUDIO = 'speech.mp3'
                        switchState('speak')
                        # Clear queue on successful match to reduce latency
                        if not is_partial:
                            clear_audio_queue()
                            break
                    elif command in ['sing','saying','black mirror']:
                        AUDIO = '08-I-Wish-it-Could-be-Christmas-Everyday.mp3'
                        switchState('speak')
                        # Clear queue on successful match to reduce latency
                        if not is_partial:
                            clear_audio_queue()
                            break
                    elif command == 'generate':
                        TEXT = xres[4].replace('.','')
                        if len(TEXT.strip()) >= 10:
                            #TEXT = "You didn't give me anything to generate"
                            switchState('generate')
                            # Clear queue on successful match to reduce latency
                            clear_audio_queue()
                            break
                    else:
                        print(f"Cannot handle '{command}'")
        #print("TranscribeEventHandler: EXIT")

def initXmasTree(darkMode):
    global TREE, STATE
    if darkMode:
        STATE = 'black'
        for i, leds in enumerate(TREE_LED_SET):
            for led in leds:
                TREE[led].color = Color('black')
        # Colour top LED white
        TREE[STAR].color = Color('black')
    else:
        assert(STATE in ['disco'])
        # Initialise the LEDs to starting colours
        colors = [Color('red'),Color('green'),Color('blue')]
        for i, leds in enumerate(TREE_LED_SET):
            for led in leds:
                TREE[led].color = colors[i]
        # Colour top LED white
        TREE[STAR].color = Color('white')

async def lightUpXmasTree():
    initXmasTree(darkMode=False)
    try:
        global TREE, TREE_LED_SET, SUPPORTED_COLORS, STATE, LAST_STATE
        while True:
            #print(f'XmasTree: {STATE} ({LAST_STATE})')
            if (STATE in ['disco','phase']):
                # Hue phase in a slow cycle through all colors
                for leds in TREE_LED_SET:
                    for led in leds:
                        TREE[led].color += Hue(deg=10)
                TREE[STAR].color = Color('white')
                LAST_STATE = STATE
            elif STATE in SUPPORTED_COLORS:
                # Solid color
                for leds in TREE_LED_SET:
                    for led in leds:
                        TREE[led].color = Color(STATE)
                if STATE not in ['black']:
                    TREE[STAR].color = Color('white')
                LAST_STATE = STATE
            else:
                # print(f"Skipping unknown state {STATE}')
                pass
            await asyncio.sleep(0.01) # non-blocking
    except:
        print("Exiting tree")
        TREE.close()
    raise KeyboardInterrupt

def playMp3(file,length):
    global PLAYING
    if PLAYING:
        print(f"Already playing song")
        return
    print(f"playMp3({file})")
    PLAYING = True
    player = vlc.MediaPlayer(file)
    player.play()
    time.sleep(length)
    player.stop()
    PLAYING = False

def generateMp3WithPolly(text, file):
    """ From AWS Getting Started Example """
    print(f"Generating polly file {file} from: '{text}'")
    polly_client = boto3.Session(region_name='us-west-2').client('polly')
    response = polly_client.synthesize_speech(VoiceId='Joanna',
                OutputFormat='mp3', 
                Text = text,
                Engine = 'neural')
    file = open(file, 'wb')
    file.write(response['AudioStream'].read())
    file.close()
    
async def waitForPolly():
    global TEXT, STATE, LAST_STATE, AUDIO
    while True:
        await asyncio.sleep(0.1)
        #print(f"polly state: {STATE}")
        if STATE == 'speak':
            # Initially tried this using asyncio.create_subprocess_exec using a local script
            """
            speechFile = 'speech2.mp3'
            process = await asyncio.create_subprocess_exec(
                'python',
                'testVlc.py',
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            process = await asyncio.create_subprocess_shell(
                f'python testVlc.py',
                stdout=PIPE,
                stderr=PIPE,
            )
            print("going into process communicate")
            (output,err) = await process.communicate()
            status = await process.wait()
            print(f"dropping out of await. STATE={STATE}, LAST_STATE={LAST_STATE}")
            """
            cwd = os.environ.get("WORKING_DIR")
            if not cwd:
                cwd = '.'
            speechFile = f'{cwd}/{AUDIO}'
            length = 360
            if AUDIO == 'speech.mp3':
                length = 10
            print(f"Using vlc to play {speechFile} - non-blocking")
            # Switched to using threads to avoid blocking
            x2 = threading.Thread(target=playMp3, args=(speechFile,length), daemon=False)
            x2.start()
            #x2.join() # uncomment this to block on completion
            print(f"dropping out after starting vlc thread. STATE={STATE}, LAST_STATE={LAST_STATE}")
            STATE = LAST_STATE
            LAST_STATE = 'speak'
            print(f"Switching back to {STATE}")
        elif STATE == 'generate':
            cwd = os.environ.get("WORKING_DIR")
            if not cwd:
                cwd = '.'
            speechFile = f'{cwd}/generate.mp3'
            print(f"Generating speech file {speechFile} - blocking")
            x1 = threading.Thread(target=generateMp3WithPolly, args=(TEXT,speechFile,), daemon=False)
            x1.start()
            x1.join() # uncomment this to block on completion
            print(f"Using vlc to play {speechFile} - non-blocking")
            # Switched to using threads to avoid blocking
            x2 = threading.Thread(target=playMp3, args=(speechFile,), daemon=False)
            x2.start()
            #x2.join() # uncomment this to block on completion
            print(f"dropping out after starting vlc thread. STATE={STATE}, LAST_STATE={LAST_STATE}")
            STATE = LAST_STATE
            LAST_STATE = 'speak'
            print(f"Switching back to {STATE}")


def synthesizeText(text):
    polly_client = boto3.Session(region_name='us-west-2').client('polly')
    response = polly_client.synthesize_speech(VoiceId='Joanna',
                                              OutputFormat='mp3', 
                                              Text = 'This is a sample text to be synthesized.',
                                              Engine = 'neural')
    with open('speech.mp3', 'wb') as file:
        file.write(response['AudioStream'].read())

            
async def monitor_queue_periodically():
    """Periodically monitor and clear the audio queue to prevent accumulation."""
    while True:
        await asyncio.sleep(5)  # Check every 5 seconds
        global audio_input_queue
        if audio_input_queue is not None:
            queue_size = audio_input_queue.qsize()
            if queue_size > 30:  # Clear if queue has more than 30 chunks
                clear_audio_queue()

async def initializeVoiceTree():
    # setup client with chosen AWS region
    client = TranscribeStreamingClient(region = "us-west-2")
    
    # start transcription to generate our async mic stream
    stream = await client.start_stream_transcription(
        language_code = "en-US",
        media_sample_rate_hz = 16000,
        media_encoding = "pcm",
    )
    handler = TranscribeEventHandler(stream.output_stream)
    await asyncio.gather(
        writeChunks(stream), 
        handler.handle_events(), 
        lightUpXmasTree(), 
        waitForPolly(),
        monitor_queue_periodically()  # Add periodic queue monitoring
    )
    #await asyncio.gather(writeChunks(stream), handler.handle_events(), lightUpXmasTree())

if __name__ == '__main__':
    def initialiseLoop():
        ret = 0
        print("initialise loop")
        try:
            asyncio.set_event_loop(asyncio.new_event_loop())
            loop = asyncio.get_event_loop()
            loop.run_until_complete(initializeVoiceTree())
            print('closing loop')
            loop.close()
        except KeyboardInterrupt:
            print('Exiting main loop')
        except awscrt.exceptions.AwsCrtError as e:
            # Can get here on boot with:
            # AWS_IO_DNS_QUERY_FAILED: A query to dns failed to resolve.
            print(f'Caught awscrt.exceptions.AwsCrtError: {type(e).__name__}: {e}')
            ret = -1
        except Exception as e:
            print(f'Caught exception: {type(e).__name__}: {e}')
            import traceback
            traceback.print_exc()
            ret = -1
        return ret

    while True:
        r = initialiseLoop()
        if r == 0:
            sys.exit(0)
        else:
            retry = 2
            print(f'Retrying after {retry} secs..')
            sleep(retry)

