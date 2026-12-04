# -*- coding: utf-8 -*-
"""通过 GitHub REST API 把 WishWell 推送到 GitHub（无需 git）。

用法：
    set GH_TOKEN=ghp_xxx            (或在项目根目录放 .gh_token 文件)
    python push_github.py [仓库名] [public|private]

注意：GitHub Pages 不能运行 FastAPI 后端，本脚本不会开启 Pages。
"""
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
API = "https://api.github.com"

FILES = {
    "README.md": "README.md",
    "requirements.txt": "requirements.txt",
    "requirements-dev.txt": "requirements-dev.txt",
    ".gitignore": ".gitignore",
    ".dockerignore": ".dockerignore",
    "Dockerfile": "Dockerfile",
    "docker-compose.yml": "docker-compose.yml",
    "start.bat": "start.bat",
    "start.sh": "start.sh",
    "deploy/pa_start.sh": "deploy/pa_start.sh",
    "deploy/pythonanywhere_setup.sh": "deploy/pythonanywhere_setup.sh",
    "push_github.py": "push_github.py",
    "backend/app.py": "backend/app.py",
    "backend/db.py": "backend/db.py",
    "backend/security.py": "backend/security.py",
    "backend/moderation.py": "backend/moderation.py",
    "backend/test_api.py": "backend/test_api.py",
    "frontend/index.html": "frontend/index.html",
    "frontend/admin.html": "frontend/admin.html",
    "data/.gitkeep": "data/.gitkeep",
}


def get_token():
    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if tok:
        return tok.strip()
    p = os.path.join(BASE_DIR, ".gh_token")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return f.read().strip()
    return None


def api(method, path, token, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "wishwell-push")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.status, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8") or "{}")
    except Exception as e:
        return 0, {"_err": str(e)}


def main():
    token = get_token()
    if not token:
        print("错误：未找到令牌。请设置环境变量 GH_TOKEN，或在项目根目录放 .gh_token 文件。")
        sys.exit(1)
    repo = sys.argv[1] if len(sys.argv) > 1 else "wishwell"
    vis = sys.argv[2] if len(sys.argv) > 2 else "public"
    if vis not in ("public", "private"):
        vis = "public"

    st, me = api("GET", "/user", token)
    if st != 200:
        print("令牌校验失败：", st, me)
        sys.exit(1)
    owner = me["login"]
    print("登录账号:", owner)

    st, r = api("GET", f"/repos/{owner}/{repo}", token)
    if st == 200:
        print(f"仓库已存在，复用: {owner}/{repo}")
    else:
        st, r = api("POST", "/user/repos", token, {
            "name": repo,
            "private": (vis == "private"),
            "auto_init": False,
            "description": "WishWell 我的愿望册 · 自定义昵称 · 加密愿望 · 审核后台",
        })
        if st not in (200, 201):
            print("创建仓库失败：", st, r)
            sys.exit(1)
        print(f"已创建仓库: {owner}/{repo} ({vis})")

    st, _ = api("GET", f"/repos/{owner}/{repo}/git/ref/heads/main", token)
    if st != 200:
        st2, init = api("PUT", f"/repos/{owner}/{repo}/contents/.gitkeep", token, {
            "message": "init", "content": base64.b64encode(b"\n").decode("ascii")})
        print(f"  初始化空仓库: HTTP {st2}")

    tree = []
    for path_in_repo, local in FILES.items():
        local_abs = os.path.join(BASE_DIR, local.replace("/", os.sep))
        if not os.path.exists(local_abs):
            print(f"  跳过（本地不存在）: {local}")
            continue
        with open(local_abs, "rb") as f:
            content = f.read()
        st, b = None, None
        for attempt in range(5):
            st, b = api("POST", f"/repos/{owner}/{repo}/git/blobs", token, {
                "content": base64.b64encode(content).decode("ascii"),
                "encoding": "base64",
            })
            if st in (200, 201):
                break
            print(f"  重试 {local} ({attempt + 1}/5): {st} {b.get('_err', '') if isinstance(b, dict) else ''}")
            time.sleep(4)
        if st not in (200, 201):
            print(f"  上传失败 {local}: {st} {b}")
            sys.exit(1)
        tree.append({"path": path_in_repo, "mode": "100644", "type": "blob", "sha": b["sha"]})
        print(f"  已准备 {path_in_repo} ({len(content) / 1024:.0f} KB)")

    st, t = api("POST", f"/repos/{owner}/{repo}/git/trees", token, {"tree": tree})
    if st not in (200, 201):
        print("创建 tree 失败：", st, t)
        sys.exit(1)
    st, c = api("POST", f"/repos/{owner}/{repo}/git/commits", token, {
        "message": "WishWell: 自定义昵称 · 加密愿望 · 审核后台",
        "tree": t["sha"],
    })
    if st not in (200, 201):
        print("创建 commit 失败：", st, c)
        sys.exit(1)

    st, ref = api("GET", f"/repos/{owner}/{repo}/git/ref/heads/main", token)
    if st == 200:
        st, ref = api("PATCH", f"/repos/{owner}/{repo}/git/refs/heads/main", token, {
            "sha": c["sha"], "force": True})
    else:
        st, ref = api("POST", f"/repos/{owner}/{repo}/git/refs", token, {
            "ref": "refs/heads/main", "sha": c["sha"]})
    if st not in (200, 201):
        print("更新分支失败：", st, ref)
        sys.exit(1)

    print("\n✅ 已提交到 main 分支")
    print(f"   仓库: https://github.com/{owner}/{repo}")
    print("   注意：GitHub Pages 不能运行 FastAPI 后端，请把前端 + 后端一起部署到服务器或容器。")


if __name__ == "__main__":
    main()
