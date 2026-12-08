// "Kiểm kê lại" (Tuyền 08/12/2026): hôm nay đã có lần chốt thì lần mới phải ghi lý do —
// máy chủ ép (`kiem_ke/lan.mo_lan`), màn chỉ hỏi tại chỗ trước khi gửi.

import { useState } from "react";

import XacNhanTaiCho from "@/components/ui/XacNhanTaiCho";
import { INPUT } from "../../form-ui";

export default function HoiLyDoLan({
  dang,
  onMo,
  onThoi,
}: {
  dang: boolean;
  onMo: (lyDo: string) => void;
  onThoi: () => void;
}) {
  const [lyDo, setLyDo] = useState("");
  return (
    <XacNhanTaiCho
      cau="Hôm nay đã kiểm kê. Kiểm lần mới — lần chốt sau cùng sẽ là số báo cáo."
      nhanDongY="Kiểm kê lại"
      dangGui={dang}
      choDongY={lyDo.trim() !== ""}
      onDongY={() => onMo(lyDo.trim())}
      onThoi={onThoi}
    >
      <label className="block w-full">
        <span className="mb-1 block text-meta text-ink-soft">Lý do kiểm lại</span>
        <input
          value={lyDo}
          maxLength={500}
          onChange={(e) => setLyDo(e.target.value)}
          placeholder="Vd: lần trước đếm sót kệ 2"
          className={INPUT}
        />
      </label>
    </XacNhanTaiCho>
  );
}
