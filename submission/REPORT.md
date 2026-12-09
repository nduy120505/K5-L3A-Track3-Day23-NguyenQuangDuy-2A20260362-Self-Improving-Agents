# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` cho toàn bộ core (dev, propose, val theo cặp, smoke), model ghi trong trace `qwen/qwen3-coder-30b-a3b-instruct` (mock, 0 USD, không gọi mạng). Không chạy live. |
| Lý do chọn ngưỡng trước val | Chốt ngưỡng ở CP2, trước khi có ứng viên và trước mọi lượt val, dùng đúng mức mẫu trong BENCHMARK: b − c ≥ 4 (4/40 cặp = +10 pp, đủ rõ so với dao động một vài bài), c ≤ 2 (tăng ròng không được che việc làm hỏng nhiều bài), c_protected = 0 và critical = 0 (cố định), Δtoken ≤ 20 % (không "cải thiện" bằng cách nhồi context), không bắt buộc ý nghĩa thống kê (40 cặp quá ít để McNemar có lực, nhưng vẫn báo p và CI 90 %, alpha 0,10). |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. Ứng viên tự tạo bằng `python run.py propose` từ `submission/idea.json` (`used_example: false`, `edited_by_human: false`), không sửa tay diff hay metadata. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 6083997cef9fdf8bdad73c2b11778bf73c4ea2dacad70bcd0754e81c23bd4c96 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15 pp |
| Dự đoán Δtoken | 15 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 19 / 14 / 1 / 6 |
| Hồi quy protected | 0 |
| Δpass | 32,50 pp |
| McNemar exact p | 0,0010 |
| Khoảng tin cậy 90 % | 20,00 đến 47,50 pp |
| Δtoken | 13,95 % |
| Quyết định | ACCEPT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Ứng viên nối 3 câu vào cuối prompt v0. (1) "Raise ValueError for empty input or a nonpositive batch size, and keep the final partial batch": cụm `chunk:edge_empty` gồm dev-chunk-50ce085b3a, dev-chunk-5a0b7d48d0, dev-chunk-f227677edf đều qua test visible nhưng trượt evaluator với tag `edge_empty`; issue của cả ba ghi "keep the final partial batch. Reject empty input and nonpositive size". (2) "Keep the first occurrence in encounter order and reverse only afterwards": cụm `dedupe:edge_order` (dev-dedupe-0ca8583033, -8b4a15e2ea, -d3da4beb4a) trượt tag `edge_order`; issue ghi "Keep the first occurrence of each item in encounter order … support reversing the output". (3) "Raise ValueError when a rolling window is nonpositive or longer than the input": cụm `moving_average:edge_window` (dev-moving-average-67f4d2b7bd, -e03ee8f35c, -fb26dc304b) trượt tag `edge_window`; issue ghi "Reject a nonpositive window and a window longer than the input, including empty input". |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | **ACCEPT** (gate thoát 0, chạy lại cho cùng JSON). Đối chiếu từng ngưỡng đã khóa: b − c = 14 − 1 = 13 ≥ min_net_gain 4; c = 1 ≤ max_broken 2; c_protected = 0 ≤ 0; critical = 0 ≤ 0; Δtoken = 13,95 % ≤ 20 %; require_significance = false nên p không quyết định, nhưng vẫn báo p = 0,0010 và CI 90 % [20,0; 47,5] pp. Sau đó release có duyệt (`release --approve`, smoke 3/3), rồi diễn tập rollback đưa `ACTIVE` về v0 (smoke 3/3, state khôi phục, snapshot v2 không tương thích bị chặn). |
| Δpass và Δtoken: dự đoán so với đo thật | Δpass dự đoán +15 pp, đo được +32,5 pp (v0 20/40 → v1 33/40): cao hơn dự đoán hơn gấp đôi, vì hai họ chunk và dedupe được sửa trọn 5/5 mỗi họ và thêm 4 bài ở họ không nhắm tới (xem dòng dưới). Δtoken dự đoán +15 %, đo được +13,95 % (466,55 → 531,65 token/tác vụ): khớp sát, vì phần nối thêm khoảng 60 token vào prompt mỗi lượt gọi. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | 15 flip. b = 14: chunk 5/5 (tag `edge_empty`, có 1 bài protected val-chunk-89d0ae5397), dedupe 5/5 (tag `edge_order`, có protected val-dedupe-461eceb584), và 4 bài ở họ ứng viên không nhắm tới: merge_config (`edge_none`), normalize_name (`edge_unicode`), paginate (`edge_bounds`), round_money (`edge_rounding`), mỗi họ 1 bài. c = 1: **val-parse-ts-dec8951ad8** (parse_ts, không protected) v0 đạt, v1 trượt evaluator với tag `edge_tz`; ứng viên không nói gì về timezone, nên đây nhiều khả năng là tác dụng phụ của prompt dài hơn hoặc dao động của mô hình mock chứ không phải do một câu cụ thể. Câu (3) về moving_average **không có tác dụng**: cả 5 bài moving_average vẫn trượt `edge_window` ở cả hai bản (0/5 → 0/5), nên giả thuyết cho cụm này chưa được xác nhận. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Chỉ 40 cặp, 5 bài mỗi họ, một seed và một lượt mock: một flip là 2,5 pp, và CI 90 % rộng tới 27,5 pp. 4 bài b ở họ không nhắm tới và 1 bài c ở parse_ts cho thấy một phần chênh lệch là nhiễu chứ không do bài học. Mode mock phản ứng theo từ khóa nên mức tăng không đại diện cho model live (BENCHMARK ghi live chỉ tăng b = 2–4). Tôi chỉ thử một ứng viên và khóa trước val nên chưa có thiên lệch chọn theo val, nhưng nếu thử thêm ứng viên trên cùng val thì val không còn độc lập. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | CHƯA ĐO. Giảng viên đo held-out sau freeze trên v0 và ứng viên đã khóa. |
| Bước tiếp theo và cách kiểm chứng | Gate ACCEPT nên không cần bước REJECT. Tiếp theo: (a) chờ held-out để xem +32,5 pp có giữ không; (b) cụm moving_average chưa được sửa: tạo một ứng viên mới chỉ nhắm `moving_average:edge_window` (ví dụ một skill riêng nêu rõ kiểm `window > len(items)` trước khi tính), khóa trước và đo trên tập khác (val_b) để tránh dùng lại val; (c) theo dõi parse_ts `edge_tz` vì đó là hồi quy duy nhất. Nếu một ứng viên sau bị REJECT: giữ ACTIVE ở v0, đọc flip c theo họ lỗi, thu hẹp câu bài học về đúng một cụm dev rồi đo lại. |
