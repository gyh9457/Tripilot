import { describe, it, expect } from 'vitest';
import {
  normalizeCoverUrl,
  isAllowedCoverUrl,
  resolveCoverSrc,
} from '@/lib/cover-image';

describe('normalizeCoverUrl', () => {
  it('http 归一为 https', () => {
    expect(normalizeCoverUrl('http://store.is.autonavi.com/showpic/a.jpg')).toBe(
      'https://store.is.autonavi.com/showpic/a.jpg',
    );
  });
  it('https 原样保留', () => {
    expect(normalizeCoverUrl('https://store.is.autonavi.com/showpic/a.jpg')).toBe(
      'https://store.is.autonavi.com/showpic/a.jpg',
    );
  });
  it('非 http(s) 协议返回 null', () => {
    expect(normalizeCoverUrl('ftp://store.is.autonavi.com/a.jpg')).toBeNull();
  });
  it('空值或非法字符串返回 null', () => {
    expect(normalizeCoverUrl(null)).toBeNull();
    expect(normalizeCoverUrl('')).toBeNull();
    expect(normalizeCoverUrl('not a url')).toBeNull();
  });
});

describe('isAllowedCoverUrl', () => {
  it('白名单主域放行', () => {
    expect(isAllowedCoverUrl('https://store.is.autonavi.com/showpic/a.jpg')).toBe(true);
  });
  it('白名单子域放行', () => {
    expect(isAllowedCoverUrl('https://img.store.is.autonavi.com/a.jpg')).toBe(true);
  });
  it('白名单外域名拒绝', () => {
    expect(isAllowedCoverUrl('https://evil.example.com/a.jpg')).toBe(false);
  });
  it('伪装后缀域名拒绝', () => {
    expect(isAllowedCoverUrl('https://store.is.autonavi.com.evil.com/a.jpg')).toBe(false);
  });
  it('非 http(s) 协议拒绝', () => {
    expect(isAllowedCoverUrl('javascript:alert(1)')).toBe(false);
  });
  it('空值拒绝', () => {
    expect(isAllowedCoverUrl(null)).toBe(false);
  });
});

describe('resolveCoverSrc', () => {
  it('白名单 http 地址归一为 https 后可用', () => {
    expect(resolveCoverSrc('http://store.is.autonavi.com/showpic/a.jpg')).toBe(
      'https://store.is.autonavi.com/showpic/a.jpg',
    );
  });
  it('白名单外返回 null（调用方回退占位）', () => {
    expect(resolveCoverSrc('https://evil.example.com/a.jpg')).toBeNull();
  });
  it('缺失返回 null', () => {
    expect(resolveCoverSrc(undefined)).toBeNull();
    expect(resolveCoverSrc(null)).toBeNull();
  });
});
