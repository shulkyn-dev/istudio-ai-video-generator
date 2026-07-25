#!/usr/bin/env python3
"""
Test script to verify subtitle generation and burning works correctly.
This tests the ASS conversion and FFmpeg subtitle filter without running the full pipeline.
"""

import os
import sys
import subprocess

# Add parent directory to path to import video_assembler
sys.path.insert(0, os.path.dirname(__file__))

from video_assembler import convert_srt_to_ass

def create_test_srt(output_path):
    """Create a simple test SRT file"""
    srt_content = """1
00:00:00,000 --> 00:00:02,000
Hello World

2
00:00:02,000 --> 00:00:04,500
This is a test

3
00:00:04,500 --> 00:00:07,000
Subtitle generation works!
"""
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(srt_content)
    print(f"✅ Created test SRT: {output_path}")

def test_srt_to_ass_conversion():
    """Test SRT to ASS conversion with both styles"""
    print("\n" + "="*60)
    print("TEST 1: SRT to ASS Conversion")
    print("="*60)
    
    test_dir = os.path.join(os.path.dirname(__file__), "test_output")
    os.makedirs(test_dir, exist_ok=True)
    
    test_srt = os.path.join(test_dir, "test.srt")
    create_test_srt(test_srt)
    
    # Test default style
    print("\n📝 Testing DEFAULT style conversion...")
    test_ass_default = os.path.join(test_dir, "test_default.ass")
    success1 = convert_srt_to_ass(test_srt, test_ass_default, "default")
    
    if success1 and os.path.exists(test_ass_default):
        print(f"✅ DEFAULT ASS created: {test_ass_default}")
        with open(test_ass_default, 'r', encoding='utf-8') as f:
            content = f.read()
            print(f"   File size: {len(content)} bytes")
            if "Style: Default" in content and "[Events]" in content:
                print("   ✅ ASS format looks correct")
            else:
                print("   ❌ ASS format may be incorrect")
    else:
        print(f"❌ DEFAULT conversion failed")
        return False
    
    # Test viral style
    print("\n📝 Testing VIRAL style conversion...")
    test_ass_viral = os.path.join(test_dir, "test_viral.ass")
    success2 = convert_srt_to_ass(test_srt, test_ass_viral, "viral")
    
    if success2 and os.path.exists(test_ass_viral):
        print(f"✅ VIRAL ASS created: {test_ass_viral}")
        with open(test_ass_viral, 'r', encoding='utf-8') as f:
            content = f.read()
            print(f"   File size: {len(content)} bytes")
            # Check for viral style color (yellow = &H00FFFF)
            if "&H00FFFF" in content:
                print("   ✅ VIRAL style (yellow) detected")
            else:
                print("   ⚠️ VIRAL style may not be correct")
    else:
        print(f"❌ VIRAL conversion failed")
        return False
    
    return True

def test_ffmpeg_subtitle_filter():
    """Test FFmpeg can use the generated ASS file"""
    print("\n" + "="*60)
    print("TEST 2: FFmpeg Subtitle Filter")
    print("="*60)
    
    test_dir = os.path.join(os.path.dirname(__file__), "test_output")
    
    # Check if we have test video (use existing or create dummy)
    test_video_in = os.path.join(test_dir, "test_input.mp4")
    test_video_out = os.path.join(test_dir, "test_with_subs.mp4")
    test_ass = os.path.join(test_dir, "test_viral.ass")
    
    # Create a simple 5-second black video if it doesn't exist
    if not os.path.exists(test_video_in):
        print("\n📹 Creating test video (5 seconds, 1920x1080)...")
        cmd_create = [
            "ffmpeg", "-y", "-f", "lavfi", 
            "-i", "color=c=black:s=1920x1080:d=5",
            "-c:v", "libx264", "-preset", "ultrafast",
            "-pix_fmt", "yuv420p",
            test_video_in
        ]
        
        try:
            result = subprocess.run(cmd_create, capture_output=True, text=True, timeout=30)
            if result.returncode == 0:
                print(f"✅ Test video created: {test_video_in}")
            else:
                print(f"❌ Failed to create test video: {result.stderr}")
                return False
        except Exception as e:
            print(f"❌ Error creating test video: {e}")
            return False
    
    # Now test subtitle burning
    if not os.path.exists(test_ass):
        print(f"❌ ASS file not found: {test_ass}")
        return False
    
    print(f"\n🔥 Burning subtitles onto video...")
    print(f"   Input: {os.path.basename(test_video_in)}")
    print(f"   ASS: {os.path.basename(test_ass)}")
    print(f"   Output: {os.path.basename(test_video_out)}")
    
    # Copy ASS to same directory as video (for relative path)
    local_ass = os.path.join(test_dir, "temp_test.ass")
    import shutil
    shutil.copy2(test_ass, local_ass)
    
    cmd_burn = [
        "ffmpeg", "-y",
        "-i", test_video_in,
        "-vf", f"subtitles='{os.path.basename(local_ass)}'",
        "-c:a", "copy",
        test_video_out
    ]
    
    print(f"\n🔧 FFmpeg command:")
    print(f"   {' '.join(cmd_burn)}")
    
    try:
        # Run from test_dir as CWD so relative path works
        result = subprocess.run(
            cmd_burn, 
            capture_output=True, 
            text=True, 
            timeout=60,
            cwd=test_dir
        )
        
        if result.returncode == 0:
            if os.path.exists(test_video_out):
                size = os.path.getsize(test_video_out)
                print(f"\n✅ SUCCESS! Video with subtitles created!")
                print(f"   Output: {test_video_out}")
                print(f"   Size: {size:,} bytes")
                print(f"\n🎬 You can play it to verify subtitles are visible!")
                return True
            else:
                print(f"\n❌ Command succeeded but output file not found")
                return False
        else:
            print(f"\n❌ FFmpeg failed with error:")
            print(result.stderr)
            return False
            
    except subprocess.TimeoutExpired:
        print(f"\n❌ FFmpeg timed out")
        return False
    except Exception as e:
        print(f"\n❌ Error running FFmpeg: {e}")
        return False

def main():
    print("\n" + "="*60)
    print("🧪 SUBTITLE GENERATION TEST SUITE")
    print("="*60)
    
    # Test 1: SRT to ASS conversion
    test1_passed = test_srt_to_ass_conversion()
    
    if not test1_passed:
        print("\n❌ Test 1 failed. Stopping here.")
        return False
    
    # Test 2: FFmpeg subtitle filter
    test2_passed = test_ffmpeg_subtitle_filter()
    
    # Summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)
    print(f"✅ Test 1 (SRT→ASS): {'PASSED' if test1_passed else 'FAILED'}")
    print(f"{'✅' if test2_passed else '❌'} Test 2 (FFmpeg): {'PASSED' if test2_passed else 'FAILED'}")
    
    if test1_passed and test2_passed:
        print("\n🎉 ALL TESTS PASSED! Subtitle generation is working!")
        print("\nℹ️  Check test_output/test_with_subs.mp4 to see subtitles")
        return True
    else:
        print("\n❌ SOME TESTS FAILED")
        return False

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
