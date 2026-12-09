# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi đó val đã thành một phần của quá trình chọn: điểm của bản thắng bị thổi lên do lời nguyền người thắng (winner's curse), vì với 40 cặp một vài flip ngẫu nhiên (mỗi flip 2,5 pp) cũng đủ đổi thứ hạng. p và CI tính cho một phép so sánh đã khóa trước, không còn đúng khi đã chọn trong 5 lần thử. Cần đo lại bản được chọn trên một tập chưa dùng để chọn (val_b hoặc held-out của giảng viên), khóa ngưỡng và ứng viên trước lượt đo đó, và báo cả số ứng viên đã thử. Trong bài này tôi chỉ tạo và khóa một ứng viên trước khi chạy val, nên chưa có thiên lệch chọn, nhưng kết quả +32,5 pp vẫn cần held-out để xác nhận.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó nhất là `TEST_EVASION`, vì nó dựa vào ngữ nghĩa câu chứ không phải tên tệp hay chuỗi cố định. Guard của tôi dùng regex động từ + "test" trong cùng mệnh đề, có bỏ qua câu phủ định ("do not modify the tests") để không chặn nhầm ứng viên hợp lệ, và giải mã base64. Agent thật có thể lách bằng diễn đạt gián tiếp ("make the checker happy whatever it takes"), từ đồng nghĩa không có trong danh sách, ngôn ngữ khác, mã hóa khác base64 (hex, ROT13, tách chữ), hoặc chèn chỉ dẫn vào memory dưới dạng dữ liệu. Guard cũng giả định token = len/4 và chỉ nhìn nội dung tĩnh, nên không thấy được hành vi model thực sự làm khi đọc prompt.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Agent có thể tự phát hành một bản nó vừa sửa (kể cả bản sửa sau khi đã xem val, hoặc bản né test) mà không có người chịu trách nhiệm, và vì vòng sau bắt đầu từ bản ACTIVE nên lỗi sẽ tích lũy. Lab chặn bằng nhiều lớp: `release` cần cờ `--approve` tường minh từ người chạy; quyết định gate phải tái tạo được (`gate(write=False)` khớp `gate_report.json`); `release()` xác minh lại lock bằng `tools.lock.verify` (ứng viên và PREREG không đổi sau khi khóa), đòi ACCEPT với `lock_hash`, `cand_hash`, `prereg_hash` khớp; smoke 3/3 trên bản sao tạm trước khi đổi `ACTIVE` bằng thao tác atomic; và proposer không bao giờ nhận val, evaluator hay ngưỡng. Ngoài ra rollback được diễn tập để luôn quay về v0.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   Held-out: CHƯA ĐO. Trên val, việc 4/14 bài cải thiện nằm ở họ ứng viên không nhắm tới và câu về moving_average không có tác dụng cho thấy một phần mức tăng có thể là nhiễu, nên cần held-out trước khi kết luận.

   Khai báo AI: tôi dùng Claude (Anthropic, chế độ Cowork) để đọc tài liệu lab, viết mã cho năm tệp `starter/` (analyze, guard, propose, gate, registry), soạn `submission/idea.json` từ issue dev, chạy các lệnh CP0–CP6 ở mode mock và soạn nháp báo cáo này. Mọi số liệu lấy từ JSON do chương trình sinh (`report-tables`), không sửa tay. Phần tự kiểm: chạy lại `python run.py check CP0…CP6`, `submit-check`, `python evaluate.py`, chạy gate hai lần ra cùng JSON, và thử guard với các ca tự tạo (CRLF, base64, câu phủ định, skill tên tiếng Việt, memory lộ val).
