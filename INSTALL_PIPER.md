# Installing Piper TTS for Better Audio Quality

The default pyttsx3 (espeak) engine can produce muffled or corrupted audio, especially with longer texts. Piper TTS provides much higher quality speech synthesis.

## Quick Installation (Raspberry Pi ARM64)

1. **Download Piper TTS binary**:
   ```bash
   cd ~/Downloads  # or any directory you prefer
   wget https://github.com/rhasspy/piper/releases/download/v1.2.0/piper_arm64.tar.gz
   tar -xzf piper_arm64.tar.gz
   sudo mv piper /usr/local/bin/piper
   sudo chmod +x /usr/local/bin/piper
   ```

2. **Download a voice model** (recommended: medium quality):
   ```bash
   # Create a directory for models
   mkdir -p ~/.local/share/piper/models
   cd ~/.local/share/piper/models
   
   # Download a medium-quality English US voice (about 40MB)
   wget https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/medium/en_US-lessac-medium.onnx
   wget https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json
   ```

3. **Set the environment variable**:
   ```bash
   # Add to your ~/.bashrc or ~/.profile for permanent setup
   export PIPER_MODEL_PATH="$HOME/.local/share/piper/models/en_US-lessac-medium.onnx"
   ```

4. **Test the installation**:
   ```bash
   echo "Hello, this is a test" | piper --model "$PIPER_MODEL_PATH" --output_file test.wav
   aplay test.wav  # Should play the audio
   ```

5. **Run your Christmas tree script**:
   ```bash
   # Make sure the environment variable is set
   export PIPER_MODEL_PATH="$HOME/.local/share/piper/models/en_US-lessac-medium.onnx"
   python offline_voice_tree.py
   ```

## Alternative: High-Quality Voice (Larger File)

For even better quality, use a high-quality model (about 90MB):
```bash
cd ~/.local/share/piper/models
wget https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/high/en_US-lessac-high.onnx
wget https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/high/en_US-lessac-high.onnx.json
export PIPER_MODEL_PATH="$HOME/.local/share/piper/models/en_US-lessac-high.onnx"
```

## Other Voice Options

Browse available voices at: https://huggingface.co/rhasspy/piper-voices/tree/v1.0.0

Popular English voices:
- `en_US-lessac-medium` - Good balance of quality and size
- `en_US-lessac-high` - Best quality, larger file
- `en_GB-alba-medium` - British English
- `en_US-joe-medium` - Male voice

## Troubleshooting

- **"piper: command not found"**: Make sure `/usr/local/bin` is in your PATH
- **"Model not found"**: Check that `PIPER_MODEL_PATH` points to the `.onnx` file (not the `.json`)
- **Permission denied**: Run `chmod +x /usr/local/bin/piper`

## Verification

When you run `offline_voice_tree.py`, you should see:
```
Using Piper TTS for high-quality speech synthesis (found at: /usr/local/bin/piper)
```

If you see "Using pyttsx3" instead, check that:
1. Piper is installed and in PATH
2. `PIPER_MODEL_PATH` environment variable is set correctly
3. The model file exists at the specified path

