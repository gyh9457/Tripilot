// frontend/src/lib/cover-image.ts
// 每日封面图 URL 处理（trip-cover-image D4/D5）。
// 存储层保留地图服务返回的原值（可能为 http），归一与校验集中在此处（单一归一点）。

/** 允许加载的地图图片域名，可用 NEXT_PUBLIC_COVER_IMAGE_HOSTS 覆盖（逗号分隔）。 */
export const COVER_IMAGE_ALLOWED_HOSTS: string[] = (
  process.env.NEXT_PUBLIC_COVER_IMAGE_HOSTS || 'store.is.autonavi.com,vdata.amap.com'
)
  .split(',')
  .map((h) => h.trim().toLowerCase())
  .filter(Boolean);

/** http → https 归一，避免混合内容拦截；非 http(s) 或无法解析时返回 null。 */
export function normalizeCoverUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null;
    parsed.protocol = 'https:';
    return parsed.toString();
  } catch {
    return null;
  }
}

/** 协议为 http/https 且域名落在白名单（含子域）才允许加载。 */
export function isAllowedCoverUrl(url: string | null | undefined): boolean {
  if (!url) return false;
  try {
    const { protocol, hostname } = new URL(url);
    if (protocol !== 'http:' && protocol !== 'https:') return false;
    const host = hostname.toLowerCase();
    return COVER_IMAGE_ALLOWED_HOSTS.some((h) => host === h || host.endsWith(`.${h}`));
  } catch {
    return false;
  }
}

/**
 * 得到可直接用于 `<img src>` 的地址：先校验白名单、再归一为 https。
 * 非法或缺失时返回 null，调用方按缺图回退占位。
 */
export function resolveCoverSrc(url: string | null | undefined): string | null {
  if (!isAllowedCoverUrl(url)) return null;
  return normalizeCoverUrl(url);
}
