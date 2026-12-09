import json
import requests
from src import config
from src.utils import extract_json_block

class LLMClient:
    def __init__(self):
        self.api_keys = config.LLM_API_KEYS
        self.current_key_index = 0
        self.base_url = config.LLM_BASE_URL.rstrip("/")
        self.model = config.LLM_MODEL

    def is_configured(self) -> bool:
        return len(self.api_keys) > 0 and bool(self.api_keys[0])

    def _get_current_key(self) -> str:
        if not self.api_keys:
            return ""
        return self.api_keys[self.current_key_index]

    def _rotate_key(self):
        """Increments the active key index to swap to the next available API key."""
        if not self.api_keys:
            return
        self.current_key_index = (self.current_key_index + 1) % len(self.api_keys)
        print(f"[LLM KEY ROTATION] Switched to API key index {self.current_key_index} of {len(self.api_keys)}")

    def generate(self, system_prompt: str, user_prompt: str, history: list = None, temperature: float = 0.1, json_mode: bool = False) -> str:
        # Determine the maximum attempts we can make based on the number of keys
        attempts = max(1, len(self.api_keys))
        
        for attempt in range(attempts):
            active_key = self._get_current_key()
            if not active_key:
                return "Error: LLM API key is missing. Please check your config/environment."

            headers = {
                "Authorization": f"Bearer {active_key}",
                "Content-Type": "application/json"
            }

            messages = [{"role": "system", "content": system_prompt}]
            if history:
                messages.extend(history)
            messages.append({"role": "user", "content": user_prompt})

            payload = {
                "model": self.model,
                "messages": messages,
                "temperature": temperature
            }

            if json_mode:
                payload["response_format"] = {"type": "json_object"}    

            try:
                response = requests.post(f"{self.base_url}/chat/completions", json=payload, headers=headers, timeout=15)
                
                # If we are rate-limited or the server has a temporary 5xx failure, rotate and retry
                if response.status_code in [401, 403, 429] or response.status_code >= 500:
                    print(f"[LLM FAILOVER WARNING] API error status {response.status_code} for key index {self.current_key_index}. Rotating key...")
                    self._rotate_key()
                    continue  # Re-evaluate the loop with the newly rotated key
                    
                if response.status_code == 200:
                    return response.json()["choices"][0]["message"]["content"].strip()
                else:
                    return f"Error: LLM API returned status {response.status_code} - {response.text}"
            except Exception as e:
                print(f"[LLM FAILOVER WARNING] Connection exception on key index {self.current_key_index}: {str(e)}. Rotating key...")
                self._rotate_key()
                continue
        
        return "Error: All available LLM API keys have been exhausted, timed out, or rate-limited."

    def generate_stream(self, system_prompt: str, user_prompt: str, history: list = None, temperature: float = 0.1):
        attempts = max(1, len(self.api_keys))
        response = None
        
        # Connection loop with rotation failover
        for attempt in range(attempts):
            active_key = self._get_current_key()
            if not active_key:
                yield "Error: LLM API key is missing."
                return

            headers = {
                "Authorization": f"Bearer {active_key}",
                "Content-Type": "application/json"
            }

            messages = [{"role": "system", "content": system_prompt}]
            if history:
                messages.extend(history)
            messages.append({"role": "user", "content": user_prompt})

            payload = {
                "model": self.model,
                "messages": messages,
                "temperature": temperature,
                "stream": True
            }

            try:
                response = requests.post(f"{self.base_url}/chat/completions", json=payload, headers=headers, stream=True, timeout=15)
                
                # Check for rate-limits or server faults before consuming stream
                if response.status_code in [401, 403, 429] or response.status_code >= 500:
                    print(f"[LLM FAILOVER WARNING] Stream error status {response.status_code} for key index {self.current_key_index}. Rotating key...")
                    self._rotate_key()
                    continue
                    
                if response.status_code != 200:
                    yield f"Error: LLM API returned status {response.status_code}"
                    return
                
                # Successfully established connection on this attempt, break retry loop
                break
            except Exception as e:
                print(f"[LLM FAILOVER WARNING] Connection exception on stream key index {self.current_key_index}: {str(e)}. Rotating key...")
                self._rotate_key()
                continue
        else:
            yield "Error: All available LLM API keys have been exhausted, timed out, or rate-limited."
            return

        # Once a connection is successfully established, read tokens
        try:
            for line in response.iter_lines():
                if line:
                    decoded_line = line.decode('utf-8').strip()
                    if decoded_line.startswith("data: "):
                        data_str = decoded_line[6:]
                        if data_str == "[DONE]":
                            break
                        try:
                            data_json = json.loads(data_str)
                            token = data_json["choices"][0]["delta"].get("content", "")
                            if token:
                                yield token
                        except Exception:
                            pass
        except Exception as e:
            yield f"\n[Stream Interrupted]: {str(e)}"

    # def generate_structured(self, system_prompt: str, user_prompt: str, pydantic_model, history: list = None, temperature: float = 0.0):
    #     """
    #     Injects target schema, requests JSON, and validates. 
    #     Note: It delegates to generate(), thereby automatically utilizing key rotation.
    #     """
    #     schema_json = json.dumps(pydantic_model.model_json_schema(), indent=2)
    #     full_system_prompt = (
    #         f"{system_prompt}\n\n"
    #         f"You MUST return a valid JSON object matching this schema:\n"
    #         f"{schema_json}"
    #     )
        
    #     raw_response = self.generate(full_system_prompt, user_prompt, history, temperature, json_mode=True)
    #     json_string = extract_json_block(raw_response)
    #     return pydantic_model.model_validate_json(json_string)
    
    def generate_structured(self, system_prompt: str, user_prompt: str, pydantic_model, history: list = None, temperature: float = 0.0):
        """
        Injects the target schema, requests a JSON output from the LLM, 
        and validates it natively against the Pydantic model.
        """
        # 1. Dynamically extract the physical fields (keys) the model is expected to return
        expected_fields = list(pydantic_model.model_fields.keys())
        schema_json = json.dumps(pydantic_model.model_json_schema(), indent=2)
        
        # 2. Inject explicit instructions to prevent schema-copying hallucinations
        full_system_prompt = (
            f"{system_prompt}\n\n"
            f"CRITICAL SCHEMA RULES:\n"
            f"- You must return an INSTANCE of the data populated with values, NOT the schema definition itself.\n"
            f"- Do NOT output schema metadata keys like 'type', 'description', or 'properties' in your root object.\n"
            f"- Your JSON response MUST be a single flat object containing exactly these fields as keys: {expected_fields}.\n\n"
            f"Target JSON Schema Reference:\n"
            f"{schema_json}"
        )
        
        raw_response = self.generate(full_system_prompt, user_prompt, history, temperature, json_mode=True)
        json_string = extract_json_block(raw_response)
        return pydantic_model.model_validate_json(json_string)  