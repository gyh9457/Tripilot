'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { api } from '@/lib/api';
import { ApiError, CreateTripRequest } from '@/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

const INTEREST_OPTIONS = ['美食', '历史', '购物', '自然', '艺术', '运动', '音乐', '科技'];
const BUDGET_OPTIONS = [
  { value: 'budget', label: '经济' },
  { value: 'medium', label: '中等' },
  { value: 'luxury', label: '高端' },
];
const PACE_OPTIONS = [
  { value: 'relaxed', label: '悠闲' },
  { value: 'moderate', label: '适中' },
  { value: 'intensive', label: '紧凑' },
];
const ACCOMMODATION_OPTIONS = [
  { value: 'hotel', label: '酒店' },
  { value: 'hostel', label: '青旅' },
  { value: 'bnb', label: '民宿' },
];

export function TripForm() {
  const router = useRouter();
  const [city, setCity] = useState('');
  const [country, setCountry] = useState('');
  const [region, setRegion] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [interests, setInterests] = useState<string[]>([]);
  const [budget, setBudget] = useState('medium');
  const [pace, setPace] = useState('moderate');
  const [accommodation, setAccommodation] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  function toggleInterest(interest: string) {
    setInterests((prev) =>
      prev.includes(interest) ? prev.filter((i) => i !== interest) : [...prev, interest],
    );
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    if (!city || !country) {
      setError('请填写城市和国家');
      return;
    }
    if (!startDate || !endDate) {
      setError('请选择日期');
      return;
    }

    const data: CreateTripRequest = {
      destination: { city, country, region: region || undefined },
      date_range: { start_date: startDate, end_date: endDate },
      preferences: {
        interests,
        budget_level: budget,
        pace,
        accommodation_type: accommodation || undefined,
      },
    };

    setLoading(true);
    try {
      const trip = await api.trips.create(data);
      router.push(`/trips/${trip.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '创建失败，请重试');
    } finally {
      setLoading(false);
    }
  }

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center py-24">
        <div className="h-8 w-8 animate-spin rounded-full border-4 border-muted border-t-primary" />
        <p className="mt-4 text-muted-foreground">AI 正在生成行程...</p>
      </div>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>创建新行程</CardTitle>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-6">
          {error && (
            <div className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">{error}</div>
          )}

          {/* 目的地 */}
          <div className="space-y-3">
            <h3 className="font-medium">目的地</h3>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="city">城市 *</Label>
                <Input id="city" placeholder="东京" value={city} onChange={(e) => setCity(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="country">国家 *</Label>
                <Input id="country" placeholder="日本" value={country} onChange={(e) => setCountry(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="region">区域</Label>
                <Input id="region" placeholder="关东" value={region} onChange={(e) => setRegion(e.target.value)} />
              </div>
            </div>
          </div>

          {/* 日期 */}
          <div className="space-y-3">
            <h3 className="font-medium">日期</h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="startDate">开始日期</Label>
                <Input id="startDate" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="endDate">结束日期</Label>
                <Input id="endDate" type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} />
              </div>
            </div>
          </div>

          {/* 偏好 */}
          <div className="space-y-3">
            <h3 className="font-medium">偏好</h3>

            <div className="space-y-1.5">
              <Label>兴趣</Label>
              <div className="flex flex-wrap gap-2">
                {INTEREST_OPTIONS.map((interest) => (
                  <button
                    key={interest}
                    type="button"
                    onClick={() => toggleInterest(interest)}
                    className={`rounded-full px-3 py-1 text-sm border transition-colors ${
                      interests.includes(interest)
                        ? 'bg-primary text-primary-foreground border-primary'
                        : 'bg-background text-muted-foreground border-input hover:border-primary'
                    }`}
                  >
                    {interest}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <div className="space-y-1.5">
                <Label>预算</Label>
                <div className="flex flex-wrap gap-2">
                  {BUDGET_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setBudget(opt.value)}
                      className={`rounded-full px-3 py-1 text-sm border transition-colors ${
                        budget === opt.value
                          ? 'bg-primary text-primary-foreground border-primary'
                          : 'bg-background text-muted-foreground border-input hover:border-primary'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5">
                <Label>节奏</Label>
                <div className="flex flex-wrap gap-2">
                  {PACE_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setPace(opt.value)}
                      className={`rounded-full px-3 py-1 text-sm border transition-colors ${
                        pace === opt.value
                          ? 'bg-primary text-primary-foreground border-primary'
                          : 'bg-background text-muted-foreground border-input hover:border-primary'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5">
                <Label>住宿</Label>
                <div className="flex flex-wrap gap-2">
                  {ACCOMMODATION_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setAccommodation(accommodation === opt.value ? '' : opt.value)}
                      className={`rounded-full px-3 py-1 text-sm border transition-colors ${
                        accommodation === opt.value
                          ? 'bg-primary text-primary-foreground border-primary'
                          : 'bg-background text-muted-foreground border-input hover:border-primary'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>

          <Button type="submit" className="w-full" size="lg">
            生成行程
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
