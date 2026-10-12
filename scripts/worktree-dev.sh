#!/usr/bin/env bash
# 初始化当前 worktree 的本地依赖，并复用主工作区的私有配置。
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
git_common_dir="$(git -C "$repo_dir" rev-parse --path-format=absolute --git-common-dir)"
main_dir="${git_common_dir%/.git}"
echo "当前工作树：$repo_dir"

if [[ ! -e "$repo_dir/backend/.env" ]]; then
    if [[ -f "$main_dir/backend/.env" && "$main_dir" != "$repo_dir" ]]; then
        ln -s "$main_dir/backend/.env" "$repo_dir/backend/.env"
        echo "已复用主工作区的 backend/.env"
    else
        cp "$repo_dir/backend/.env.example" "$repo_dir/backend/.env"
        echo "已生成 backend/.env；请填入 LLM_API_KEY 和随机 JWT_SECRET 后重新运行。" >&2
        exit 1
    fi
fi

if ! grep -q '^LLM_API_KEY=.' "$repo_dir/backend/.env" || \
    grep -q '^LLM_API_KEY=sk-mock-api-key$' "$repo_dir/backend/.env"; then
    echo "backend/.env 中缺少可用的 LLM_API_KEY；请配置后重新运行。" >&2
    exit 1
fi

for cert in localhost.pem localhost-key.pem; do
    if [[ ! -e "$repo_dir/certs/$cert" && ! -L "$repo_dir/certs/$cert" && \
          -f "$main_dir/certs/$cert" && "$main_dir" != "$repo_dir" ]]; then
        ln -s "$main_dir/certs/$cert" "$repo_dir/certs/$cert"
    fi
done
if [[ ! -f "$repo_dir/certs/localhost.pem" || ! -f "$repo_dir/certs/localhost-key.pem" ]]; then
    "$repo_dir/scripts/setup-https.sh"
fi

cd "$repo_dir"
make dev-db
(
    cd backend
    uv sync --extra dev
    uv run alembic upgrade head
)
if [[ ! -d frontend/node_modules ]]; then
    (cd frontend && npm ci)
fi

exec make dev
