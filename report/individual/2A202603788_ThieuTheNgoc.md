# Báo cáo cá nhân — Day18 Track3: Memory Systems for AI Agent

## Thông tin và cách tái hiện

- Họ và tên: Thiều Thế Ngọc
- MSSV: 2A202603788
- Link repo: [GitHub](https://github.com/BFNGOC2/K5-L3B-Track3-Day18-ThieuTheNgoc-2A202603788-MemorySystems4Agent)
- Commit code đã chạy: cập nhật sau khi commit các thay đổi trong working tree.
- Môi trường: Windows, Python 3.13.13; chạy core ở chế độ offline, không dùng API key.
- Lệnh cài đặt: `python -m pip install -r lab/config/requirements.txt`
- Lệnh kiểm tra: xem log trong `lab/results/`; các lệnh pytest dùng `--basetemp .pytest-tmp` vì thư mục temp mặc định trên máy không có quyền truy cập.

## Thiết kế CP1–CP3

- `estimate_tokens` dùng công thức xác định `ceil(số ký tự sau strip / 4)`; chuỗi rỗng có 0 token. Đây là ước lượng ký tự, không phải tokenizer của một model.
- `UserProfileStore` mã hóa ID thành thư mục riêng dưới `profiles/`, lưu hồ sơ Markdown `User.md`, hỗ trợ đọc/ghi/sửa đúng lần xuất hiện đầu tiên và đo kích thước theo byte. Đường dẫn được kiểm tra sau resolve để không thoát khỏi root.
- `extract_profile_updates` lưu các field có cấu trúc cho tên, nơi ở, nghề nghiệp, style, mối quan tâm, đồ uống, món ăn và thú cưng. Câu hỏi/nhắc recall bị bỏ qua; location họp, role đùa và nghề/nơi cũ trong câu đính chính không thay fact mới. Interests và style được hợp nhất qua các lượt để giữ preference trước đó.
- `CompactMemoryManager` tách context theo user và thread, giữ các message gần nhất, chuyển phần cũ thành summary có giới hạn, giữ summary trước qua nhiều lần compact và đếm số lần compact.
- Baseline chỉ dùng message trong cùng user/thread. Advanced cập nhật hồ sơ xuống đĩa, vì vậy instance mới có thể đọc lại; câu trả lời kết hợp profile với summary/recent của thread, rồi tìm câu phù hợp trong thread khi câu hỏi cần chi tiết chưa có field hồ sơ. Prompt tính profile, summary và message đang giữ, trong đó message hiện tại chỉ tính một lần.

## Hai bảng benchmark CP4

### Standard — 10 conversations, 101 training turns, 14 recall questions

| Agent    | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
| -------- | ----------------: | ----------------------: | -------------------: | ---------------: | --------------------: | ----------: |
| Baseline |             2,413 |                  11,273 |                 0.00 |             1.00 |                     0 |           0 |
| Advanced |             3,753 |                  24,733 |                 1.00 |             5.00 |                   373 |           0 |

### Long-context Stress — 1 conversation, 16 training turns, 3 recall questions

| Agent    | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
| -------- | ----------------: | ----------------------: | -------------------: | ---------------: | --------------------: | ----------: |
| Baseline |             2,781 |                  22,746 |                 0.00 |             1.00 |                     0 |           0 |
| Advanced |             2,943 |                   9,161 |                 1.00 |             5.00 |                   245 |          18 |

### Công thức và phạm vi phép đo

- Recall chuẩn hóa NFC và `casefold()`: đủ tất cả chuỗi expected được 1; một phần được 0.5; không có hoặc expected rỗng được 0.
- Quality mỗi câu recall bằng `4 × recall_points + 1 nếu response không rỗng` (nếu response rỗng thì cộng 0), rồi lấy trung bình. Đây là heuristic ngoại tuyến; điểm 1 khi trả lời sai nhưng không rỗng cho thấy nó không thay đánh giá ngữ nghĩa.
- Agent tokens cộng estimate của user và assistant một lần cho mọi training và recall turn. Prompt tokens cộng profile, summary, các message context thực sự giữ và user hiện tại đúng một lần ở mỗi lượt. Cả hai dùng cùng estimator.
- Memory growth là tổng byte của hồ sơ các user duy nhất trong suite sau trừ trước; Baseline bằng 0. Compactions cộng mọi training và recall thread.
- Runner dùng state tạm mới cho mỗi agent và suite. Mỗi câu recall được hỏi ngay sau conversation tương ứng trong một thread mới; agent không nhận `expected_contains`.
- Benchmark chạy hai lần với cùng kết quả. Log lần chạy đầu ở `lab/results/benchmark.txt`, lần đối chiếu ở `lab/results/benchmark-repeat.txt`.

## Phân tích và test CP5

Advanced đạt recall 1.00 trên cả hai suite; Baseline đạt 0.00 vì câu recall chạy trong thread mới và không có persistent profile. Ở Standard, Advanced xử lý 24,733 prompt tokens so với 11,273 của Baseline và chưa cần compact; chi phí hồ sơ cùng việc giữ context trong suite ngắn làm prompt cao hơn. Ở Stress, compact chạy 18 lần và Advanced xử lý 9,161 prompt tokens, thấp hơn 22,746 của Baseline, trong khi vẫn recall đầy đủ các fact được hỏi. Memory profile tăng 373 byte ở Standard và 245 byte ở Stress.

Bốn test cá nhân chính kiểm tra CRUD hồ sơ, compact giữ recent, recall sau instance mới/đối chứng Baseline, và prompt load trên thread dài. Có thêm test kiểm tra bỏ câu hỏi recall, correction nghề, đồ uống, isolation khi hai user dùng cùng thread ID, và recall chi tiết thread chưa có trong profile. `pytest-student.txt` ghi 6 test pass; `pytest-core.txt` ghi 27 test cố định pass. Toàn suite có 53 test pass.

Các lỗi được phát hiện và sửa trong lúc kiểm tra gồm: summary bị bọc lặp làm cắt mất fact cũ; location của cuộc họp bị hiểu là nơi ở; chức danh cũ xuất hiện trong câu đính chính ghi đè nghề mới; câu hỏi recall không có dấu hỏi ghi vào hồ sơ; style mới thay mất các preference trước; và Baseline lấy một từ ngay trong câu hỏi làm ký ức. Các test hồi quy và benchmark cuối cùng xác nhận những trường hợp này.

Giới hạn: extraction và câu trả lời offline dựa trên một số mẫu/cụm tiếng Việt cùng danh sách địa danh helper, không thay thế hiểu ngôn ngữ tự nhiên tổng quát. Summary là heuristic cắt/gộp câu; profile bảo toàn một số fact ổn định, nhưng summary không bảo đảm giữ mọi chi tiết hội thoại. Token là ước lượng ký tự, còn recall là so chuỗi nên cả hai không đo chất lượng LLM thật hoặc chi phí API.

## Bonus và tự đánh giá

- Bonus: không thực hiện live mode, confidence threshold hoặc memory decay.
- Tự đánh giá bản nháp theo bằng chứng hiện có: C1 5/5, C2 10/10, C3 15/15, C4 10/10, C5 15/15, C6 10/10, C7 10/10, C8 10/10, C9 5/5, C10 9/10 — tổng 99/100. C10 còn thiếu commit cuối trong báo cáo; cập nhật sau khi commit.
- Bonus tự đánh giá: B1 0/3, B2 0/3, B3 0/4 — tổng 0/10 vì không triển khai bonus.
- Đây là bản tự chấm tham khảo từ log và rubric; người nộp cần tự xác nhận trước khi gửi.

## AI, tài liệu tham khảo và khó khăn

- Công cụ AI: OpenAI Codex hỗ trợ đọc yêu cầu, triển khai/gỡ lỗi code, xây test hồi quy và diễn giải benchmark. Code được kiểm tra bằng fixed autograder, test cá nhân, frozen checker và chạy benchmark lặp lại.
- Tài liệu dùng: README, `docs/RULES.md`, `docs/contracts.md`, `docs/CHECKPOINTS.md`, `docs/RUBRIC.md`, `docs/SUBMISSION.md` và starter code của repository.
- Khó khăn chính là phân biệt fact hiện tại với fact cũ hoặc nhiễu trong câu tiếng Việt, cùng việc giữ summary hữu ích qua nhiều lần compact. Quyết định triển khai là dùng field hồ sơ có cấu trúc cho recall và giữ recent messages nguyên văn trong compact context.
