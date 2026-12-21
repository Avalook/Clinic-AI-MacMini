import { requireNavAccess } from "@/lib/clinic-session";
import NoVaVi from "./NoVaVi";

export const dynamic = "force-dynamic";
export const metadata = { title: "Nợ và ví khách" };

export default async function TrangNoVaVi() {
  await requireNavAccess("/no-va-vi");
  return <main className="page-in min-w-0 space-y-4 p-4 lg:p-5">
    <header className="space-y-1">
      <h1 className="text-title font-semibold text-ink">Nợ và ví khách</h1>
      <p className="text-meta text-ink-muted">Khách còn nợ theo số ngày nợ; xoá nợ và khôi phục có lý do, ghi lại ai bấm.</p>
    </header>
    <NoVaVi />
  </main>;
}
