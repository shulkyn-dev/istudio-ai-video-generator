import requests
import os

class OpenAITTSClient:
    def __init__(self, api_key=None):
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        self.base_url = "https://api.openai.com/v1/audio/speech"
        
    def generate_audio(self, text, voice="alloy", model="tts-1", output_path="output.mp3"):
        if not self.api_key:
            raise ValueError("OpenAI API Key is missing.")
            
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        data = {
            "model": model,
            "input": text,
            "voice": voice
        }
        
        try:
            response = requests.post(self.base_url, headers=headers, json=data)
            
            if response.status_code == 200:
                with open(output_path, "wb") as f:
                    f.write(response.content)
                return output_path
            else:
                raise Exception(f"OpenAI API Error: {response.status_code} - {response.text}")
                
        except Exception as e:
            print(f"Error generating audio: {e}")
            raise e

    def transcribe_audio(self, audio_path):
        """
        Uses OpenAI Whisper to get word-level timestamps.
        """
        if not self.api_key:
            raise ValueError("OpenAI API Key is missing.")
            
        url = "https://api.openai.com/v1/audio/transcriptions"
        headers = {
            "Authorization": f"Bearer {self.api_key}"
        }
        
        try:
            with open(audio_path, "rb") as f:
                files = {
                    "file": (os.path.basename(audio_path), f, "audio/mpeg"),
                    "model": (None, "whisper-1"),
                    "response_format": (None, "verbose_json"),
                    "timestamp_granularities[]": (None, "word")
                }
                
                response = requests.post(url, headers=headers, files=files)
                
            if response.status_code == 200:
                return response.json()
            else:
                raise Exception(f"Whisper API Error: {response.status_code} - {response.text}")
                
        except Exception as e:
            print(f"Error transcribing audio: {e}")
            raise e
