#!/usr/bin/env bash
# setup-https.sh — 为本地开发生成 HTTPS 证书
# 优先使用 mkcert，若不可用则回退到 OpenSSL 自签名证书

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CERTS_DIR="$(cd "$SCRIPT_DIR/../certs" && pwd)"
DOMAINS="localhost 127.0.0.1 ::1"

echo "=== Tripilot HTTPS 证书设置 ==="

if command -v mkcert &>/dev/null; then
    echo "mkcert 已安装，使用 mkcert 生成可信任的证书..."
    if ! mkcert -install 2>/dev/null; then
        echo "  (mkcert CA 已安装或安装失败，继续生成证书)"
    fi
    cd "$CERTS_DIR"
    # JAVA_HOME="" 绕过 Java keytool 错误（若未安装 Java）
    JAVA_HOME="" mkcert -cert-file localhost.pem -key-file localhost-key.pem $DOMAINS
    echo "证书已生成到 $CERTS_DIR/"
else
    echo "mkcert 未安装，使用 OpenSSL 生成自签名证书..."
    echo "提示：安装 mkcert（brew install mkcert && mkcert -install）可获得浏览器信任的证书。"
    openssl req -x509 -newkey rsa:4096 -sha256 -days 3650 -nodes \
        -keyout "$CERTS_DIR/localhost-key.pem" \
        -out "$CERTS_DIR/localhost.pem" \
        -subj "/CN=localhost/O=Development/C=US" \
        -addext "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:::1"
    echo "自签名证书已生成到 $CERTS_DIR/"
    echo "⚠️  浏览器会提示证书不受信任，请手动接受。"
fi

echo ""
echo "=== 设置完成 ==="
echo "现在运行 make dev 将以 HTTPS 启动服务："
echo "  前端: https://localhost:3000"
echo "  后端: https://localhost:8000"