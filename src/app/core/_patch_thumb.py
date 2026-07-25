"""Patch generate_thumbnail_prompt_two_phase in api_client.py"""
import os

target = os.path.join(os.path.dirname(__file__), "api_client.py")

with open(target, "r", encoding="utf-8") as f:
    content = f.read()

# Find the function
start_marker = "    def generate_thumbnail_prompt_two_phase(self, topic, image_path=None, text_lang=\"Auto\", thumbnail_text=\"\", user_instructions=\"\"):"
end_marker = "        return self._run_bot_task(prompt)"

start_idx = content.find(start_marker)
if start_idx == -1:
    print("ERROR: Function start not found!")
    exit(1)

# Find end - the last occurrence of end_marker after start_idx within this function
# We need to find the end_marker that belongs to this function
search_from = start_idx
end_idx = -1
while True:
    idx = content.find(end_marker, search_from)
    if idx == -1:
        break
    # Check if this is still within the same function (before next def at same indent)
    next_def = content.find("\n    def ", start_idx + len(start_marker))
    if next_def == -1 or idx < next_def:
        end_idx = idx + len(end_marker)
        search_from = idx + 1
    else:
        break

if end_idx == -1:
    print("ERROR: Function end not found!")
    exit(1)

print(f"Found function at chars {start_idx}..{end_idx}")
print(f"Old function length: {end_idx - start_idx} chars")

new_function = '''    def generate_thumbnail_prompt_two_phase(self, topic, image_path=None, text_lang="Auto", thumbnail_text="", user_instructions=""):
        """
        Smart thumbnail prompt generation.
        
        WITH reference + instructions: creates EDIT instruction (reference will be passed to model)
        WITH reference, no instructions: creates style-matched generation prompt
        WITHOUT reference: creative mode
        """
        # Text language instruction
        if text_lang == "EN":
            lang_instruction = "All text on the image must be in ENGLISH"
        elif text_lang == "RU":
            lang_instruction = "All text on the image must be in RUSSIAN Cyrillic"
        else:  # Auto
            lang_instruction = "Text language: English for international topics, Russian Cyrillic for Russian audience"
        
        # Text specification
        if thumbnail_text:
            text_spec = f'The image must contain large bold text saying exactly: "{thumbnail_text}". {lang_instruction}'
        else:
            text_spec = "DO NOT add any text to the image. The image should be purely visual with NO text, NO letters, NO words."
        
        # User instructions
        instructions_block = ""
        if user_instructions and user_instructions.strip():
            instructions_block = user_instructions.strip()
        
        if image_path:
            if instructions_block:
                # MODE: EDIT reference image based on user instructions
                print(f"\\U0001f3a8 [Edit Mode] Creating edit instruction for reference...")
                
                vision_prompt = f"""You are an image editing instruction writer. The user has a reference thumbnail and wants specific changes.

ANALYZE the reference image briefly (internal only), then write a SHORT edit instruction.

USER WANTS TO CHANGE: "{instructions_block}"
Topic: "{topic}"
{text_spec}

Write a CONCISE edit instruction (20-40 words) that tells the image model WHAT TO CHANGE and WHAT TO KEEP.

FORMAT: "Edit this image: [what to change]. Keep [what to preserve unchanged]."

RULES:
- Be specific about the change requested
- Explicitly say what to KEEP from the original
- 20-40 words maximum
- Plain text, no formatting
- Do NOT describe the entire image from scratch
- Focus on the DIFFERENCE between current and desired result

EXAMPLES:
- User says "измени справа персонажа" -> "Edit this image: replace the character on the right side with a mysterious hooded figure. Keep the left character, background, text, and overall composition unchanged."
- User says "сделай фон темнее" -> "Edit this image: darken the background to deep black/navy. Keep all characters, text, and foreground elements unchanged."
- User says "добавь огонь" -> "Edit this image: add dramatic fire effects in the background. Keep all existing elements, characters, and text unchanged."

Return ONLY the edit instruction. No explanations."""
                
            else:
                # MODE: Reproduce reference style for new topic
                print(f"\\U0001f3a8 [Style Match Mode] Creating prompt from reference style...")
                
                if thumbnail_text:
                    text_analysis = "- Note text style (font, size, color, position) for similar styling"
                else:
                    text_analysis = "- IGNORE any text on the image completely"
                
                vision_prompt = f"""You are an expert image generation prompt writer. Analyze the provided reference image and write a generation prompt.

ANALYZE the reference image (internal):
- Visual style, composition, colors, lighting, mood
- Subjects/people: appearance, expressions, positions
- Background and visual effects
{text_analysis}

Write a CONCISE generation prompt (40-70 words) for a YouTube thumbnail.

Topic: "{topic}"
{text_spec}

Rules:
- Match the reference VISUAL STYLE: same colors, composition, lighting
- Keep similar composition and layout
- 40-70 words, plain text with commas
- High contrast, vibrant colors, professional quality
- Dramatic lighting

Return ONLY the generation prompt. No explanations."""
            
            try:
                result = self._run_bot_task(vision_prompt, is_image=True, image_path=image_path)
                if result and "Error" not in str(result):
                    mode = "edit" if instructions_block else "style-match"
                    print(f"   \\u2705 Prompt created ({mode} mode)!")
                    return result
                else:
                    print(f"   \\u26a0 Vision analysis failed, switching to creative mode")
            except Exception as e:
                print(f"   \\u26a0 Vision error: {e}, switching to creative mode")
        
        # No reference OR reference failed - creative generation
        print(f"\\U0001f3a8 [Creative Mode] Generating creative thumbnail prompt...")
        extra = f'\\nApply these changes: {instructions_block}' if instructions_block else ''
        prompt = f"""Write an image generation prompt for a YouTube thumbnail about: "{topic}"
{text_spec}{extra}
Rules:
- 40-70 words, plain text with commas
- Cinematic, dramatic lighting, vibrant saturated colors  
- High contrast, professional quality, sharp details
- Bold eye-catching composition

Return ONLY the prompt text, no explanations."""
        return self._run_bot_task(prompt)'''

content = content[:start_idx] + new_function + content[end_idx:]

with open(target, "w", encoding="utf-8") as f:
    f.write(content)

print(f"New function length: {len(new_function)} chars")
print("PATCH APPLIED SUCCESSFULLY!")
