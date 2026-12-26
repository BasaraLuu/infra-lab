import requests

url = "http://localhost:8000/v1/models"
r = requests.get(url, timeout=5)

print("HTTP", r.status_code)

data = r.json()
model1 = data["data"][0]["id"]
model2 = data["data"][0]["max_model_len"]
print("id:", model1)
print("max_model_len:", model2)


url = "http://localhost:8000/v1/chat/completions"

payload = {
    "model": "qwen3-8b-awq",
    "messages": [
        {"role": "user", "content": "请用一句话解释什么是 vLLM"}
    ],
    "max_tokens": 64,
    "chat_template_kwargs": {"enable_thinking": False},
}

try:
    resp = requests.post(url, json=payload, timeout=120)
    resp.raise_for_status()
    print("HTTP", resp.status_code)
    data = resp.json()
    print(data["choices"][0]["message"]["content"])
    print(data["usage"])
except requests.exceptions.RequestException as e:
    print("请求失败:", e)
