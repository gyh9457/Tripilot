import { redirect } from 'next/navigation';

// 规划入口为侧边栏「规划中」经根路径对话页，本路由保留为语义化重定向 + 测试覆盖，
// 直接访问 /trips/new 仍落到 /。
export default function NewTripPage() {
  redirect('/');
  return null;
}
