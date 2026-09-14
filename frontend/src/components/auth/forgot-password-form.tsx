'use client';

import { useState } from 'react';
import { ApiError } from '@/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { api } from '@/lib/api';
import Link from 'next/link';

export function ForgotPasswordForm() {
  const [email, setEmail] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [sent, setSent] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    if (!email) {
      setError('请填写邮箱');
      return;
    }
    setLoading(true);
    try {
      await api.auth.forgotPassword(email);
      // 防邮箱枚举：无论邮箱是否注册都展示同一提示。
      setSent(true);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError('提交失败，请重试');
      }
    } finally {
      setLoading(false);
    }
  }

  if (sent) {
    return (
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <CardTitle className="text-[18px] font-semibold">重置链接已发送</CardTitle>
          <CardDescription>若该邮箱已注册，重置链接已发送</CardDescription>
        </CardHeader>
        <CardContent>
          <p className="text-center text-sm text-muted-foreground">
            没收到？{' '}
            <Link href="/login" className="underline underline-offset-4 hover:text-primary">
              返回登录
            </Link>
          </p>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card className="w-full max-w-md">
      <CardHeader className="text-center">
        <CardTitle className="text-[18px] font-semibold">找回密码</CardTitle>
        <CardDescription>输入注册邮箱，我们将发送重置链接</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-4">
          {error && (
            <div className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">
              {error}
            </div>
          )}
          <div className="space-y-2">
            <Label htmlFor="email">邮箱</Label>
            <Input
              id="email"
              type="email"
              placeholder="user@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={loading}
            />
          </div>
          <Button type="submit" className="w-full" disabled={loading}>
            {loading ? '提交中...' : '发送重置链接'}
          </Button>
          <p className="text-center text-sm text-muted-foreground">
            想起来了？{' '}
            <Link href="/login" className="underline underline-offset-4 hover:text-primary">
              返回登录
            </Link>
          </p>
        </form>
      </CardContent>
    </Card>
  );
}
