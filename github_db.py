import os
import json
import base64
import requests

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
REPO_NAME = os.getenv("GITHUB_REPO", "kyusung-blip/gostop-web").strip()

# 메모리 캐시 (GitHub API 지연 및 토큰 미설정 시 즉시 백업)
MEMORY_CACHE = {}

def _headers():
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json"
    }

def load_json(file_path):
    if GITHUB_TOKEN and REPO_NAME:
        url = f"https://api.github.com/repos/{REPO_NAME}/contents/{file_path}"
        try:
            res = requests.get(url, headers=_headers(), timeout=5)
            if res.status_code == 200:
                data = res.json()
                content = base64.b64decode(data["content"]).decode("utf-8")
                parsed = json.loads(content)
                MEMORY_CACHE[file_path] = (parsed, data["sha"])
                return parsed, data["sha"]
            else:
                print(f"[GitHub Load Error] {res.status_code}: {res.text}")
        except Exception as e:
            print(f"[GitHub Load Exception] {e}")

    # GitHub 로드 실패 시 메모리 캐시 또는 로컬 파일에서 읽기
    if file_path in MEMORY_CACHE:
        return MEMORY_CACHE[file_path]
    if os.path.exists(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            parsed = json.load(f)
            return parsed, None
    return {}, None

def save_json(file_path, data_dict, sha=None, message="Update data"):
    # 먼저 로컬 및 메모리 캐시에 즉시 반영 (로비 튕김 원천 차단)
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data_dict, f, ensure_ascii=False, indent=2)
    MEMORY_CACHE[file_path] = (data_dict, sha)

    if GITHUB_TOKEN and REPO_NAME:
        url = f"https://api.github.com/repos/{REPO_NAME}/contents/{file_path}"
        # 최신 sha가 없으면 한 번 조회해서 충돌 방지
        if not sha:
            get_res = requests.get(url, headers=_headers(), timeout=5)
            if get_res.status_code == 200:
                sha = get_res.json().get("sha")

        content_str = json.dumps(data_dict, ensure_ascii=False, indent=2)
        b64_content = base64.b64encode(content_str.encode("utf-8")).decode("utf-8")
        payload = {
            "message": message,
            "content": b64_content
        }
        if sha:
            payload["sha"] = sha

        try:
            res = requests.put(url, headers=_headers(), json=payload, timeout=5)
            if res.status_code in (200, 201):
                new_sha = res.json().get("content", {}).get("sha", sha)
                MEMORY_CACHE[file_path] = (data_dict, new_sha)
                return True
            else:
                print(f"[GitHub Save Error] {res.status_code}: {res.text}")
        except Exception as e:
            print(f"[GitHub Save Exception] {e}")

    return True
