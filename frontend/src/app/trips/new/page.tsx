import { redirect } from 'next/navigation';

// 新建行程的统一入口在侧边栏「＋ 新建行程」与列表空态按钮，均直指根路径的新对话页(在该处建会话并规划)。
// 本路由保留为语义化重定向 + 测试覆盖，直接访问 /trips/new 仍落到 /。
export default function NewTripPage() {
  redirect('/');
  return null;
}
