import json
import time
import streamlit as st
from github import Github

# Streamlit Secrets에서 정보 로드
# GITHUB_TOKEN = "ghp_..."
# REPO_NAME = "username/gostop-game"

def get_repo():
    g = Github(st.secrets["GITHUB_TOKEN"])
    return g.get_repo(st.secrets["REPO_NAME"])

def load_json(file_path):
    repo = get_repo()
    contents = repo.get_contents(file_path)
    data = json.loads(contents.decoded_content.decode("utf-8"))
    return data, contents.sha

def save_json(file_path, data, sha, message="Update data"):
    repo = get_repo()
    json_str = json.dumps(data, ensure_ascii=False, indent=2)
    repo.update_file(file_path, message, json_str, sha)

def update_heartbeat(user_id):
    """접속 상태 유지 (10초 이내 갱신 시 온라인으로 간주)"""
    users, sha = load_json("data/users.json")
    if user_id in users:
        users[user_id]["last_seen"] = time.time()
        save_json("data/users.json", users, sha, f"Heartbeat: {user_id}")
    return users
