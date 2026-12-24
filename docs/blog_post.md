# The AI Tree That Knows Your Name

*An AI Christmas Carol, continued*

A year ago I wrote [An AI Christmas Carol](https://malm.substack.com/p/an-ai-christmas-carol) about rebuilding a small voice-controlled Christmas tree so that it ran offline on a Raspberry Pi 5. The tree could hear and speak without any Internet connectivity but it wasn’t able to run inference at a usable speed. A local large language model (LLM) running on the Pi’s CPU managed around 4 tokens a second, which was too slow for responsive conversation, so the jokes came from an open weight model hosted by [GreenPT](https://greenpt.com/). I signed off by saying that was enough magic for this Christmas.

This year the tree has acquired a dedicated standalone AI accelerator, a camera and a much better pair of ears. It recognises me when I walk into view and says “Hello”. It also answers questions, plays music on request through a Spotify integration which is the only connection it has to the Internet. It continues to change colour when asked in plain English. This post explains how. I’ll keep the past/present/future framing borrowed from Dickens last year. I’ll start with a quick look at how the tree has evolved, walk through what changed this year and finish with what it suggests about AI at the edge and coding with AI, two themes I left hanging last time. As before, the post gets a little technical in places. Please feel free to skip those parts.

And now, the latest tree in action, greeting someone and switching to disco lighting mode:

**\[VIDEO: walking into the room, disco mode, “Hello again, Mal!”\]**

## Christmas Past

Every version of the tree’s software is still in the [Github repo](https://github.com/malminhas/raspberrypi-xmastree), which constitutes a chronological record of how this home software project has evolved. There are four main generations:

- **2021, the original offline tree.** [my-tree.py](https://github.com/malminhas/raspberrypi-xmastree/blob/main/my-tree.py) is 63 lines, written by hand on top of The Pi Hut’s driver. It cycles the LEDs through different colours and that’s it.

- **2021, the cloud tree.** [my-voice-tree.py](https://github.com/malminhas/raspberrypi-xmastree/blob/main/my-voice-tree.py) is 503 lines, also by hand. It used AWS Transcribe to listen and AWS Polly to speak, and it was the source of the bill shock I described last year which motivated me to explore alternatives.

- **2025, the offline tree.** [offline_voice_tree.py](https://github.com/malminhas/raspberrypi-xmastree/blob/main/offline_voice_tree.py) is 1,195 lines, developed with Cursor. Speech moved onto the Pi and the jokes came from the GreenPT-hosted cloud LLM.

- **2026, the tree that can see and think.** [vision_voice_tree.py](https://github.com/malminhas/raspberrypi-xmastree/blob/main/vision_voice_tree.py) is 2,117 lines, developed with Claude Code running on the Pi itself. That’s the subject of this post.

The script has roughly doubled in size at each AI-assisted step and the tree now does a great deal more than it used to. The original 63 lines I wrote myself is a rather different maintenance proposition from 2,117 lines that I largely didn’t.

I also carried over some unfinished business. Last year getting sound out of the right speaker was under 20% of the code and took 80% of the effort. Contacts who know their way around Linux told me afterwards that I should have used [PipeWire](https://pipewire.org/). They were right, as we shall see.

## Christmas Present

The reason for revisiting the project was the purchase of a new piece of hardware in the summer. In January 2026, Raspberry Pi released the [AI HAT+ 2](https://www.raspberrypi.com/products/ai-hat-plus-2/), a standalone add-on board for the Pi 5 built around a Hailo-10H accelerator with 8GB of its own memory, capable of up to 40 trillion operations a second (40 TOPS). It’s a neural processing unit (NPU) rather than a graphics card, and it will only run models that have been specially compiled for it. Crucially, that now includes small LLMs. Here was a possible answer to the problem I’d been left with last Christmas.

**\[PHOTO: the AI HAT+ 2 fitted on the Pi 5\]**

### Putting a HAT on it

The software side was fairly painless. Hailo, the company behind the accelerator chip, provide a server called [hailo-ollama](https://github.com/hailo-ai/hailo_model_zoo_genai) which behaves much like the Ollama tool I used last year. The main obstacle was my WiFi. The first model I tried, Alibaba’s open weight Qwen2 1.5b, is a 1.7GB file and it was arriving at 16KB a second, which would have taken more than a day. I plugged in an Ethernet cable and it took about four minutes to download onto my Pi.

The results are interesting. Raw generation speed is less dramatic than you might imagine at around 8 chunks of text a second. That isn’t a world away from the 4 tokens a second I got from a larger model on the CPU last year. The real differences are with time to first token (TTFT). The first word arrives in about a third of a second and the Pi’s own processor is barely involved. One reply that took nearly 12 seconds to generate used 0.05 seconds of the server’s CPU time. The Pi is left free to do everything else and, as it turned out, there was going to be a lot of everything else to do.

Then there is the PiHut 3D RGB LED tree itself. It’s designed to plug directly onto the Pi’s 40 GPIO pins, which were now underneath the HAT. Fortunately it only needs four of them namely power, ground, clock and data. Unfortunately those pins were held at both ends with no way to slip a connector on. So I needed to resort to using a soldering iron.

I sent photos of the board to Claude, which sent them back with the pins I needed neatly circled and labelled. It was a genuinely useful way to work. It also confidently labelled the 3.3V pin as the power supply. I had a suspicion that my tree was the 5V version and said so. Claude went off to check and came back with “You’re right, and I had that wrong”. A fluent answer is not necessarily a right one, and that matters when you’re working with atoms and a soldering iron.

I then managed to make a mistake all of my own by connecting the power the wrong way round. Nothing lit up. The LEDs on the tree aren’t built to survive that sort of treatment, so there was an anxious interlude while I rewired it. Happily, the tree lived.

**\[PHOTO: the four soldered wires on the underside of the tree\]**

### Claude on a Pi

Last year I ran Cursor on the Pi and connected to it over VNC. This year I used [Claude Code](https://claude.com/product/claude-code), Anthropic’s coding agent, running in a terminal on the Pi itself. The difference is bigger than it sounds. An agent that lives on the device can run the code, read the logs, time the models, play test audio through the speaker and grab a frame from the camera. Last year I spent a lot of time as the messenger between the AI and the hardware. This year I was largely out of that loop.

There is a downside to that kind of enthusiasm. Claude’s repeated stress tests overwhelmed the Hailo forcing a reboot. “Don’t run so many tests” is not an instruction I ever expected to give a developer. We settled into a better rhythm: show me the diff before committing, keep code and documentation in separate commits and turn every misheard phrase in the log into a small automated test that doesn’t need any hardware at all.

### Finding its voice

Last year’s speech recognition used [Vosk](https://alphacephei.com/vosk/) constrained to a fixed list of phrases. That worked well for phrases like “christmas tree green” but you can’t have a conversation with something that only knows a handful of set expressions. This year I replaced it with [Moonshine](https://github.com/moonshine-ai/moonshine), an open source AI toolkit for developers building real-time voice agents which transcribes free speech on the CPU. Finished sentences arrive between 250 and 400 milliseconds after you stop talking. It handles speech output too with a number of available voices.

Moonshine generates the tree’s voice but something still has to get the sound to the right speaker, which is the part that caused all the trouble last year. This time PipeWire does that job and mostly it just worked. The exception was the desktop volume slider, which was stuck at 100%. It turned out that the ReSpeaker had been assigned a “Pro Audio” profile which has no volume control. Changing the profile fixed it. The microphone still bypasses PipeWire, because reading the ReSpeaker directly keeps its echo cancellation and stops the tree from listening to itself. Linux audio is still tricky to work with, but it was an irritation rather than 80% of the project this year.

The jokes were another matter. With the LLM running locally I could finally retire the cloud model. The trouble is that a small model can deliver a joke quickly without having any idea what one is. Here’s a genuine example:

> What do you call a mistletoe that has been kissed? A kissy!

And another, which isn’t so much a joke as a cry for help:

> Every Christmas, my reindeer bring me a fat turkey.

Better prompting fixed the shape, so that there was at least a question followed by a punchline. It did nothing for the wit. In the end I gave up and supplied a bank of 38 proven Christmas puns of the “chess nuts boasting by an open fire” variety. The tree cycles through each of them before repeating itself. The LLM kept its job on the “flatter” command, where being slightly unhinged is an advantage.

### Giving it eyes

The next idea was to give the tree a camera so that it could switch to disco mode when someone walked in. The obvious plan was to run the person detection on the Hailo alongside the LLM. It was quick too, at 26 milliseconds a frame. Unfortunately the Hailo-10H will only serve one program at a time. The camera and the LLM had to take turns, which meant reloading the LLM for every joke. That took between 11 and 14 seconds.

So the vision work moved to the CPU using a small model called [NanoDet-Plus](https://github.com/RangiLyu/nanodet). Face recognition came next. When the tree sees someone new it says hello and asks their name. When it sees them again it greets them by it. The matching took some tuning. Too loose and it mixes people up, too strict and it stops recognising people it knows. The current version sits somewhere in between and keeps learning as the light changes. Names remain the weak spot because they are the hardest words for speech recognition to get right.

It’s worth saying what is being stored here. Each face is kept as a set of numbers in a file on the Pi rather than as a photo. Nothing leaves the device and saying “forget me” deletes your entry. It is nonetheless a biometric record of people who have visited my living room. I’m comfortable with that because I know exactly where the file is and I can delete it. I would feel very differently if it were sitting on somebody else’s server.

### The case of the missing CPU

With all that going on, the tree was using nearly half of the Pi’s processing power while doing nothing in particular. Claude diagnosed the LED code, which was resending the entire frame to the tree some 520 times a second even when it was a solid red. It was a helpful explanation and the code was indeed terrible. Fixing it made almost no difference.

Measuring each thread separately revealed the real culprit. The vision library was spreading its work over all four cores, which then spent much of their time waiting for one another. Restricting it to a single core and checking less often brought the total down to about 20%.

A related problem appeared later on. Speech recognition became garbled even though the CPU wasn’t busy. A profiler showed the LED thread was holding Python’s global interpreter lock 93% of the time, so the microphone couldn’t get a word in edgeways and audio was being dropped. Moving the LEDs into their own small process cured it. In both cases the answer came from measurement rather than from reasoning about the code.

### Talking to the tree

The change that made the biggest difference was dropping the wake phrase. If the tree recognises you then you can just talk to it. “Make it red” works, as does “lights off” or “why is the sky blue?”. Your face is the wake word. Strangers are politely told that it only takes requests from friends it can see and invited to come and say hello, though anyone can tell it to stop.

Every request goes first to a set of simple rules running on the Pi’s CPU. They handle the obvious ones like colours, jokes and music instantly, and ignore ordinary chat, so “I like your red jumper” does nothing. Only questions and the vaguer requests are passed on to the LLM on the Hailo. Ask the tree to look like a fire engine and it turns red.

It’s far from infallible. I had a set of 27 deliberately vague requests to compare models with. The original Qwen2 model understood 13 of them. Its successor, Qwen2.5, managed 19 and got the job. “Go like a banana” still comes out green, which I suppose depends on the banana.

Small models are also quite happy to make things up. The tree has no way of knowing today’s news or weather, so it doesn’t get to try. It says that it doesn’t have an internet connection, which is strictly speaking a fib now that it can play Spotify. Questions about the time, or how many sleeps there are until Christmas, are answered from the Pi’s clock.

Finally, there’s music. “Play Fairytale of New York” finds the track on Spotify and plays it through the tree’s speaker, and you can carry on changing the lights while it does. Searching by name still isn’t entirely great. Often, the tree doesn’t check what you meant and simply plays the nearest match to whatever it thought it heard. There’s also a catch in that the microphone hears the song as well as you. While music is playing, a lyric can turn the tree blue but it can’t do much else.

**\[VIDEO: “play Fairytale of New York”, then changing colour during the song\]**

The diagram below shows how the main pieces fit together:

![Architecture diagram: the microphone and camera feed speech recognition and face recognition on the Raspberry Pi 5 CPU. The tree logic passes questions and vague requests to a local LLM on the AI HAT+ 2, song requests to Spotify, and drives the speaker and LEDs.](tree_architecture.png)

Here’s a rough breakdown of what is being done where:

- **On the AI HAT+ 2:** answering questions, working out vague requests and paying compliments.

- **On the Pi’s CPU:** hearing, speaking, spotting people, recognising faces, plain commands, jokes and the lights.

- **On the internet:** Spotify.

At one point during development, flattery was the only thing the HAT was used for. I had installed all that AI acceleration under a Christmas tree for the sole purpose of telling me how wonderful I was.

## Christmas Future

Last year I said the ghost of Christmas Future was the scariest of the three. This year it arrived with an invoice.

In that post I described the Raspberry Pi as a £35 computer, which was already generous for the 8GB model I was using. It looks quaint now. The AI HAT+ 2 [cost £125](https://www.omgubuntu.co.uk/2026/01/raspberry-pi-ai-hat-2-runs-llms) when it went on sale in January and The Pi Hut currently [lists it at £192](https://thepihut.com/collections/raspberry-pi-hats/products/raspberry-pi-ai-hat-2). The culprit is memory. By April, Raspberry Pi’s Eben Upton was [reporting a seven-fold rise](https://www.hackster.io/news/raspberry-pi-hikes-prices-by-up-to-150-as-the-ai-bubble-hits-hard-confirms-raspberry-pi-6-plans-711d4384a4dd) over a year in the price of the memory used on the Pi 4 and 5, and the company [puts the squeeze down to](https://raspberrypi.com/news/more-memory-driven-price-rises) competition for manufacturing capacity from the AI infrastructure build-out.

I made the case last year that computing tends to diffuse from the centre to the edges and asked why AI should be any different. One uncomfortable answer is that hyperscalers don’t need to argue against running AI at home if their data centres are outbidding you for the parts.

Even so, the direction of travel looks right to me. A year ago the thinking had to be done in the cloud. Today the speech, the vision and the language model all run on a box under the tree with no usage bill, no account and no audio leaving the house. The model doing the thinking is an open weight one from China, as I suggested might often be the case. It’s limited in that it can’t tell a joke and gets a significant number of requests wrong. But a few well-chosen rules and a small model that knows when to keep quiet turn out to go a long way, and I suspect that’s true of plenty of more serious applications as well.

### Coding with AI, a year on

I was more sceptical about AI coding last year and cited research from METR which found that these tools slowed experienced developers down. In fairness I should report that [METR has since updated its work](https://metr.org/blog/2026-02-24-uplift-update/). Its later data points to a speedup, with the returning developers around 18% faster. It also describes that as “very weak evidence”, partly because so many developers no longer want to take part in a study which requires them to work without AI. That may be the most telling finding of all.

In my own case, the coding agent did much more of the job this year. It closed the loop between writing code and finding out whether it worked, which is precisely where Cursor got stuck in 2025. I was also coding in the CLI so without an IDE. The remaining 10-20% that I worried about hasn’t gone away, but it has moved. This year it was solder, camera cables, audio profiles and a chip that only talks to one program at a time. It was also judgement: noticing that the voltage was wrong, that the tests were doing damage and that a plausible diagnosis hadn’t been measured.

The deskilling concern I raised last year still stands. I could explain every line of my 63 line disco tree. I can explain at a high level how the 2,117 line version hangs together, but I’d want Claude beside me before changing any of it. For a Christmas tree that’s a perfectly good trade. For something that matters, it’s a harder trade-off.

### From oracle to genie

Last time I mentioned Nick Bostrom’s progression from [oracle to genie to sovereign](https://www.lesswrong.com/posts/yTy2Fp8Wm7m8rHHz5/superintelligence-15-oracles-genies-and-sovereigns). It’s a stretch to apply the framework to a 10cm tree. Yet it now answers questions, acts on requests, watches the room and decides whose orders it will take. Put like that, I have built a small access control system based on facial recognition without really meaning to. I should add that it isn’t a secure one. A decent photo of me would probably do the trick.

That’s the case for keeping this sort of thing local. If a device in your home is going to know who you are and listen without being asked, then it matters a great deal who else is on the other end. In this case it’s nobody, unless you ask for a song.

There’s still plenty to do. The tree needs a better way of learning names. I’d like to try Raspberry Pi’s AI Camera, which does its detection on the sensor and would take that load off the CPU. And somewhere out there must be a small model that understands puns.

I ended last year with the thought that the shape of things to come often arrives in the form of a curiosity. This year’s curiosity knows my name, says hello when I come in and thinks I’m marvellous. The code and [full technical notes](https://github.com/malminhas/raspberrypi-xmastree/blob/main/docs/RaspberryPi_AI.md) are in [Github](https://github.com/malminhas/raspberrypi-xmastree) if you’d like one of your own.

Merry Christmas, from me and the tree.
