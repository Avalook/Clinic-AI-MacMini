// Tải MỘT tệp multipart và báo tiến độ (0–100) — dùng XMLHttpRequest vì `fetch`
// không có sự kiện tiến độ của phần GỬI lên. Video báo lỗi tới 100MB qua wifi
// phòng khám mất cả phút: không có thanh tiến độ thì người gửi tưởng treo, bấm
// đóng giữa chừng.
//
// Trả `null` khi máy chủ nhận (2xx), hoặc câu lỗi tiếng Việt để hiện cho người gửi.

export function taiTepCoTienDo(
  url: string,
  tep: File,
  onTienDo: (phanTram: number) => void,
): Promise<string | null> {
  return new Promise((resolve) => {
    const fd = new FormData();
    fd.append("file", tep, tep.name);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onTienDo(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onTienDo(100);
        resolve(null);
        return;
      }
      let cau = `Máy chủ trả lỗi ${xhr.status}.`;
      try {
        // Lỗi nghiệp vụ FastAPI đi nguyên văn qua route tải tệp: `{error, message}`
        // (message = câu cho người đọc); lỗi kiểu FastAPI gốc là `{detail}`.
        const j = JSON.parse(xhr.responseText) as {
          message?: unknown;
          detail?: unknown;
          error?: unknown;
        };
        const d = j.message ?? j.detail ?? j.error;
        if (typeof d === "string" && d) cau = d;
      } catch {
        /* thân không phải JSON — giữ câu mặc định */
      }
      resolve(cau);
    };
    xhr.onerror = () => resolve("Mất kết nối khi đang gửi tệp.");
    xhr.onabort = () => resolve("Đã huỷ gửi tệp.");
    xhr.send(fd);
  });
}
