#!/usr/bin/env python3
"""Test word-by-word subtitles with viral style"""

import os
import sys
import subprocess

sys.path.insert(0, os.path.dirname(__file__))
from video_assembler import convert_srt_to_ass

test_dir = os.path.join(os.path.dirname(__file__), "test_output")
test_srt = os.path.join(test_dir, "test_words.srt")
test_ass = os.path.join(test_dir, "test_words_viral.ass")
test_video_in = os.path.join(test_dir, "test_input.mp4")
test_video_out = os.path.join(test_dir, "test_words_final.mp4")

print("🧪 Testing WORD-BY-WORD Viral Subtitles")
print("="*60)

# Convert SRT to ASS with VIRAL style
print("\n1️⃣ Converting SRT to ASS (VIRAL style)...")
if convert_srt_to_ass(test_srt, test_ass, "viral"):
    print(f"   ✅ ASS created: {test_ass}")
else:
    print("   ❌ Conversion failed")
    sys.exit(1)

# Check if test video exists
if not os.path.exists(test_video_in):
    print("\n2️⃣ Creating test video...")
    cmd = [
        "ffmpeg", "-y", "-f", "lavfi",
        "-i", "color=c=black:s=1920x1080:d=5",
        "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p",
        test_video_in
    ]
    subprocess.run(cmd, capture_output=True)
    print(f"   ✅ Test video created")

# Burn subtitles
print("\n3️⃣ Burning WORD-BY-WORD subtitles...")
cmd_burn = [
    "ffmpeg", "-y",
    "-i", test_video_in,
    "-vf", f"subtitles='{os.path.basename(test_ass)}'",
    "-c:a", "copy",
    test_video_out
]

result = subprocess.run(cmd_burn, capture_output=True, text=True, cwd=test_dir)

if result.returncode == 0 and os.path.exists(test_video_out):
    size = os.path.getsize(test_video_out)
    print(f"   ✅ SUCCESS!")
    print(f"   Output: {test_video_out}")
    print(f"   Size: {size:,} bytes")
    print("\n" + "="*60)
    print("🎬 Opening video to preview...")
    subprocess.run(["open", "-a", "QuickTime Player", test_video_out])
else:
    print(f"   ❌ Failed: {result.stderr}")
    sys.exit(1)
