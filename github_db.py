import json
import time
import streamlit as st
from github import Github, GithubException

def get_repo():
    g = Github(st.secrets["GITHUB_TOKEN"])
    return g.get_repo(st.secrets["REPO_NAME"])

def load_json(file_path):
    repo = get_repo()
    contents = repo.get_contents(file_path)
    raw_text = contents.decoded_content.decode("utf-8").strip()
    if not raw_text:
        return {}, contents.sha
    data = json.loads(raw_text)
    return data, contents.sha

def save_json(file_path, data, sha, message="Update data"):
    """동시 접속 충돌(409) 발생 시 최신 sha를 다시 받아 최대 3회 자동 재시도"""
    repo = get_repo()
    json_str = json.dumps(data, ensure_ascii=False, indent=2)
    
    for attempt in range(3):
        try:
            repo.update_file(file_path, message, json_str, sha)
            return
        except GithubException as e:
            if e.status == 409 and attempt < 2:
                # 다른 기기에서 먼저 수정한 경우 최신 sha만 다시 가져와 재시도
                latest = repo.get_contents(file_path)
                sha = latest.sha
                time.sleep(0.3)
            else:
                raise e
