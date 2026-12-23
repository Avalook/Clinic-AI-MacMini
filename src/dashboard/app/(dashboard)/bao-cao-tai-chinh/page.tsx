import { requireNavAccess } from "@/lib/clinic-session";
import BaoCaoTaiChinh from "./BaoCaoTaiChinh";

export const dynamic = "force-dynamic";
export const metadata = { title: "Báo cáo tài chính" };

export default async function TrangBaoCaoTaiChinh() {
  await requireNavAccess("/bao-cao-tai-chinh");
  return <main className="page-in min-w-0 space-y-4 p-4 lg:p-5">
    <header className="space-y-1">
      <h1 className="text-title font-semibold text-ink">Báo cáo tài chính</h1>
      <p className="text-meta text-ink-muted">Doanh thu, dòng tiền và nghĩa vụ là ba số khác nhau. Bấm vào con số để xem nó đến từ đâu.</p>
    </header>
    <BaoCaoTaiChinh />
  </main>;
}
