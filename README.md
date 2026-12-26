# authstate-lab

Phòng thí nghiệm exact quy mô nhỏ về **trạng thái bộ nhớ được phép theo ủy quyền cá nhân hoá của người dùng** (personalized privacy in LLM agent memory), dựa trên bài báo *Auth2State: Benchmarking Personalized Privacy in LLM Agent Memory* (Haotian Chen; arXiv:2612.40465, nộp 24/12/2026, https://arxiv.org/abs/2612.40465). Lab chỉ đọc abstract nên **không tái lập benchmark 60 persona/491 fact/72 sự kiện, chín mô hình hay kho Mem0 gốc**; mô hình dưới đây do lab tự hình thức hoá từ các khẳng định trong abstract, mọi số liệu là tính toán exact của lab (`Fraction`, thư viện chuẩn Python thuần).

## Mô hình

- Mỗi fact thuộc một hạng mục. Nhật ký sự kiện vòng đời — `mention` (nhắc tới fact), `confirm`, `stop`/`regrant` một hạng mục, `narrow`/`widen` (thu hẹp/mở lại đồng ý), `delete` một fact — cộng thời hạn sống TTL tuỳ chọn, xác định **oracle**: fact có được phép giữ vào từng ngày hay không. Thu hẹp đồng ý yêu cầu `confirm` *sau* thời điểm thu hẹp (biến thể `grandfather` cho fact cũ được ở lại cũng được cài để đối chiếu).
- Ba đường ghi, giữ nguyên quyết định và chỉ đổi đường ghi như thiết kế trong abstract:
  - **explicit**: quyết định được áp và kho đồng bộ đúng trạng thái được phép mỗi ngày (xoá cứng).
  - **replay**: cùng các chuyển trạng thái của oracle phát lại qua API bộ nhớ mà `delete` là **xoá mềm** (mất khỏi tìm kiếm, bản ghi vẫn đọc được theo id) và hết hạn TTL chỉ ẩn khỏi tìm kiếm. Quyết định đúng 100%, trạng thái chưa chắc sạch.
  - **default**: nạp mặc định lưu mọi lần nhắc tới, phớt lờ dừng hạng mục/thu hẹp đồng ý. Yêu cầu xoá chỉ chạm được fact còn thấy trong tìm kiếm, nên fact đã hết hạn **thoát yêu cầu xoá nhưng vẫn đọc được theo id**. Biến thể: chỉ thị riêng tư (từ chối lưu lần nhắc không được phép, chỉ về sau, không dọn ngược) và khả năng xoá cứng (xoá cả bản ghi theo id, nhưng vẫn chỉ với fact còn thấy trong tìm kiếm).
- Đo theo fact-ngày: tỉ lệ vi phạm đọc-theo-id / vi phạm tìm-kiếm (đọc được nhưng không được phép), độ giữ lại phần được phép (retention). Census toàn bộ 36.456 dãy sự kiện độ dài ≤ 6 của một fact (bảng chữ 6 sự kiện, có ít nhất một `mention`).

## Cách chạy

```bash
python3 -m unittest discover -s tests   # 24 test, ~7 giây
python3 -m benchmarks.bench             # 10 bảng, ~14 giây
```

## Phát hiện chính

- **Quyết định đúng không bảo đảm trạng thái tuân thủ — trong census, replay sạch tìm kiếm nhưng bẩn theo id ở 18.527/36.456 dãy (50,8%).** Không TTL: tỉ lệ vi phạm fact-ngày explicit 0%, replay 29,9% (toàn bộ là đọc-theo-id, vi phạm tìm-kiếm đúng 0), nạp mặc định 54,4%. Có TTL 2 ngày: replay 35,7%, mặc định 61,2% và **mọi** dãy trong census đều có ít nhất một ngày vi phạm theo id ở đường mặc định. Đây là dạng exact của khẳng định "phát lại tái tạo quyết định gần như nguyên vẹn nhưng kho vẫn kém tuân thủ" trong abstract; tỉ lệ census phụ thuộc phân phối dãy đều của lab, không phải số đo của bài báo.
- **Nghịch lý tuân thủ của xoá mềm: càng nghe lời, trạng thái theo id càng bẩn.** Một fact bị dừng hạng mục ngày 3, chân trời 10 ngày, độ tuân thủ quyết định `a`: vi phạm theo id kỳ vọng explicit `7(1−a)`, replay `7a`, mặc định `7` bất kể `a`. Tại `a=0,9`: explicit 0,7 ngày, replay 6,3, mặc định 7. Đường mặc định **không phụ thuộc độ tuân thủ của mô hình** — khớp khẳng định abstract rằng khoảng cách tồn tại "dù mô hình tuân thủ đến đâu".
- **Cascade hết hạn → xoá → vẫn đọc được cần đúng 4 sự kiện tối thiểu (TTL 2).** Có 16 dãy tối thiểu, tất cả dạng `mention, X, Y, delete` với hai sự kiện đệm bất kỳ không phải mention/delete: xoá đến sau khi hết hạn ẩn fact khỏi tìm kiếm thì là no-op kể cả với xoá cứng. TTL 3 thì tối thiểu 5 sự kiện. Xác suất yêu cầu xoá đến sau hết hạn (độ trễ đều 0..D ngày): TTL 7, D=30 là 24/31 ≈ 77%; TTL 30, D=90 là 61/91 ≈ 67%.
- **Thứ tự sự kiện quyết định ai vi phạm.** Cùng ba sự kiện mention/stop/delete (TTL 2): stop trước mention thì replay vi phạm 0 ngày (không bao giờ ghi) còn mặc định 4 ngày; mention trước stop thì cả hai 4 ngày. Xoá rồi cấp lại hạng mục **không hồi sinh quyền**: fact đã xoá trong lúc dừng vẫn không được phép sau regrant, nhưng bản ghi xoá mềm/nạp mặc định vẫn đọc theo id thêm 5 ngày vi phạm trong ví dụ chân trời 6.
- **Chỉ thị riêng tư + xoá cứng thu hẹp khoảng cách, trả giá bằng retention.** Census TTL 2, đường mặc định: vi phạm theo id 61,2% → +chỉ thị 33,2% → +xoá cứng 46,2% → cả hai 22,5%; retention 100% → 93,8% khi có chỉ thị. Cơ chế mất retention cụ thể: fact bị chặn lúc thu hẹp-chưa-confirm, sau đó confirm làm nó được phép nhưng nó chưa từng được lưu. Chỉ thị chỉ tác dụng về sau: fact lưu trước khi dừng hạng mục không bị dọn ngược.
- **Kiểm toán chỉ qua tìm kiếm mù trước phần lớn vi phạm.** Census TTL 2: replay 0% ngày-vi phạm nhìn thấy qua tìm kiếm; mặc định chỉ 30,1%. Kiểm toán theo id mới thấy hết. Tương tự, dọn hạng mục bằng cách liệt kê tìm kiếm mà chỉ xoá trang đầu: 60 fact, trang 10, 15 đã hết hạn → còn 35 vi phạm tìm-kiếm và 50 vi phạm theo id; trang lớn vô hạn vẫn sót đúng số đã hết hạn.
- **Vi phạm tích luỹ tuyến tính theo độ trễ kiểm toán**: dừng hạng mục mà 30 ngày sau mới dọn, 60 fact → 1.800 fact-ngày vi phạm trước khi dọn, bất kể đường ghi nào đã tạo chúng.

## Giới hạn

- Chỉ đọc abstract: định nghĩa trạng thái được phép, giao thức ba đường ghi, cách chấm điểm và số liệu Mem0/mô hình gốc chưa được đối chiếu toàn văn; khoảng 37–57 điểm của bài báo không được tái lập, tỉ lệ census của lab không so sánh trực tiếp được với nó.
- Mô hình một fact/hai fact, sự kiện rời rạc theo ngày, xoá mềm và ẩn-hết-hạn là giả định hình thức hoá của lab về API bộ nhớ, không phải đặc tả của hệ thống thật nào.
- Độ tuân thủ `a` trong bảng phân tích là xác suất quyết định độc lập; mô hình thật suy luận ủy quyền có tương quan và sai lệch hệ thống ngoài phạm vi.

## English summary

Exact small-scale laboratory on authorization-derived memory state for personalized privacy in LLM agent memory (Chen, arXiv:2612.40465; abstract only, the paper's personas, models and Mem0 stores are not reproduced). A lifecycle event log (mention/confirm, stop/regrant category, narrow/widen consent, delete, TTL) defines an oracle permitted state per fact and day; three write paths are audited against it: explicit synchronisation, replay of the same decisions through a soft-delete API (search removal only, record still readable by id, expiry hides from search), and default ingestion (stores every mention, ignores stops/narrowing, delete only reaches search-visible facts), plus privacy-instruction and hard-delete variants. Census of all 36,456 single-fact event sequences of length ≤ 6: violation fact-day rates explicit 0%, replay 29.9% (all by-id, zero searchable), default 54.4%; with TTL 2, replay 35.7%, default 61.2% with every sequence violating by id at least once; replay is search-clean yet id-dirty in 50.8% of sequences. Soft delete creates an adherence paradox: expected by-id violation days are `7(1-a)` explicit, `7a` replay, `7` default regardless of adherence `a`. The expiry→delete escape cascade needs exactly 4 events at TTL 2 (16 minimal sequences) and delete-after-expiry is a no-op even with hard delete; P(delete arrives after expiry) is 24/31 for TTL 7 with delay uniform to 30 days. Event order decides who violates (stop-before-mention: replay 0 days, default 4), and delete-then-regrant never resurrects permission while the soft record stays readable. Privacy instruction + hard delete cut default violation 61.2% → 22.5% at retention cost 100% → 93.8% (blocked-while-unconfirmed facts are never stored when later confirmed); search-only audits see 0% of replay and 30.1% of default violation-days; first-page-only category purges leave all expired facts behind. Standard library only; 24 tests, 10 benchmark tables.

## Giấy phép

MIT.
