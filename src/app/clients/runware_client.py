import requests
import os
import uuid
import time
import json

class RunwareClient:
    def __init__(self, api_key=None):
        self.api_key = api_key or os.environ.get("RUNWARE_API_KEY")
        self.base_url = "https://api.runware.ai/v1" 
        
    def generate_image(self, prompt, model="runware:100@1", width=1024, height=576, aspect_ratio=None):
        """
        Generates an image using Runware API.
        aspect_ratio: "16:9" for horizontal (1920x1080), "9:16" for vertical (1080x1920), or None for custom/defaults.
        """
        # Override dimensions only if standard aspect ratio is requested
        if aspect_ratio == "9:16":
            width, height = 576, 1024  # Vertical (Shorts/Reels)
        elif aspect_ratio == "16:9":
            width, height = 1024, 576  # Horizontal (YouTube)
            
        if not self.api_key:
            raise ValueError("Runware API Key is missing.")
            
        if not self.api_key:
            raise ValueError("Runware API Key is missing.")
            
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        # Unique task UUID
        task_uuid = str(uuid.uuid4())
        
        payload = [
            {
                "taskType": "imageInference",
                "taskUUID": task_uuid,
                "positivePrompt": prompt,
                "width": width,
                "height": height,
                "modelId": model
            }
        ]
        
        try:
            # 1. Request Generation
            response = requests.post(f"{self.base_url}", headers=headers, json=payload)
            
            if response.status_code != 200:
                print(f"Runware API Status: {response.status_code}")
                # return error but let app handle it
                return {"error": f"API Error {response.status_code}: {response.text}"}
                
            data = response.json()
            
            # Case A: Immediate Result (Sync)
            if "data" in data and len(data["data"]) > 0:
                result = data["data"][0]
                if result.get("imageURL"):
                    return {"image_url": result.get("imageURL"), "seed": result.get("seed")}
            
            # Case B: Async Task (check for taskUUID)
            # Runware frequently returns { "data": [ { "taskUUID": "..." } ] } initially
            # We might need to handle this if simple POST doesn't return image.
            # However, standard /v1 usually waits if not specified otherwise or is fast.
            # If no imageURL, we assume error or basic ack.
            
            if "data" in data and len(data["data"]) > 0:
                 res = data["data"][0]
                 if "error" in res:
                     return {"error": str(res["error"])}
                 if not res.get("imageURL"):
                     return {"error": "No imageURL in response (Async not fully implemented)"}
                     
            if "errors" in data:
                 return {"error": str(data["errors"])}
            
            return data
            
        except Exception as e:
            msg = f"Runware Connection Error: {e}"
            print(msg)
            return {"error": msg}

    def generate_thumbnail(self, prompt):
        """Generate a 1376x768 PNG thumbnail using Runware (google:4@2)."""
        # Uses explicit dimensions, overriding '16:9' or '9:16' logic because aspect_ratio is None
        return self.generate_image(prompt, model="google:4@2", width=1376, height=768, aspect_ratio=None)

    def generate_video(self, input_image_url, prompt, duration=5, model="klingai:6@0"):
        """
        Generate a video using KlingAI (via Runware) from an existing image URL.
        Duration: 5 or 10 seconds.
        """
        if not self.api_key:
            raise ValueError("Runware API Key is missing.")
            
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        task_uuid = str(uuid.uuid4())
        
        payload = [
            {
                "taskType": "videoInference",
                "taskUUID": task_uuid,
                "model": model, # "klingai:6@0" (standard) or "klingai:6@1" (pro/HQ?)
                "outputFormat": "mp4",
                "duration": duration,
                "numberResults": 1,
                "includeCost": True,
                "frameImages": [
                    {
                        "inputImage": input_image_url
                    }
                ],
                "CFGScale": 0.5,
                "positivePrompt": prompt
            }
        ]
        
        try:
            # 1. Request Generation
            # Runware Video is usually Async! The endpoint returns a task UUID, 
            # and we might need to poll if the client doesn't handle WebSocket.
            # However, for simple REST usage, we might get an initial "pending" status.
            # Let's see if we can just wait a bit or if we need a loop.
            
            print(f"[Runware] Starting KlingAI Video Gen (UUID: {task_uuid})...")
            response = requests.post(f"{self.base_url}", headers=headers, json=payload, timeout=60)
            
            if response.status_code != 200:
                print(f"[Runware] API Error: {response.text}")
                return {"error": f"API Error {response.status_code}: {response.text}"}
                
            data = response.json()
            
            # Runware usually returns { "data": [ { "taskUUID": "...", "status": "pending" ... } ] }
            # We need to poll for the result. Not clear if 'imageInference' blocks or not from previous code.
            # Previous generate_image code checks for 'imageURL' immediately. 
            # For video, it's likely async.
            
            if "data" in data and len(data["data"]) > 0:
                # Check if we got a direct result (unlikely for video methods but possible)
                res = data["data"][0]
                if res.get("guideVideoUrl") or res.get("videoURL"):
                     return res.get("guideVideoUrl") or res.get("videoURL")
                     
                # Start Polling (Wait up to 3-4 mins for Kling)
                print("[Runware] Queued. Polling for result...")
                max_retries = 90 # 90 * 2s = 3 mins
                
                poll_payload = [{"taskType": "getResponse", "taskUUID": task_uuid}]
                
                for attempt in range(max_retries):
                    time.sleep(3)
                    
                    # Log every 10 attempts (30 seconds)
                    if attempt % 10 == 0 and attempt > 0:
                        print(f"[Runware] ... Still waiting for Video ({task_uuid[:8]}...) - {attempt*3}s elapsed")

                    try:
                        poll_resp = requests.post(self.base_url, headers=headers, json=poll_payload)
                        if poll_resp.status_code != 200:
                            print(f"[Runware] Poll Error: {poll_resp.status_code}")
                            continue
                            
                        p_data = poll_resp.json()
                        if "data" in p_data and len(p_data["data"]) > 0:
                            res = p_data["data"][0]
                            # Check status or result
                            if res.get("guideVideoUrl") or res.get("videoURL"):
                                return res.get("guideVideoUrl") or res.get("videoURL")
                            
                            # If error in result
                            if res.get("error"):
                                return {"error": res.get("error")}
                                
                            # If still pending/processing, loop continues
                    except Exception as e:
                        print(f"[Runware] Polling Exception: {e}")
            
            return data # Return raw data if timeout
            
            return data # Return raw data if we can't parse
            
        except Exception as e:
            return {"error": str(e)}
