import { redirect } from 'next/navigation';

// 新建行程的入口统一收敛到根路径的新对话页(在该处建会话并规划),
// /trips 列表页仍保留指向此处的链接以保可达性。
export default function NewTripPage() {
  redirect('/');
  return null;
}
