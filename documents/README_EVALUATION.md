# EduSim-Agent — Evaluation Concepts, Results & Interpretation

Tài liệu này giải thích các khái niệm đánh giá (Evaluation), kết quả thực tế từ **Phase 4 & Phase 5** và ý nghĩa kỹ thuật của từng chỉ số trong dự án **EduSim-Agent**.

---

## 1. Triết lý đánh giá & chống rò rỉ dữ liệu (Zero Leakage)

Hệ thống AI Agent gồm 2 tầng cần đo lường độc lập:
1. **Tầng truy xuất (Hybrid RAG):** Có tìm đúng đoạn tài liệu kỹ thuật gốc không?
2. **Tầng chấm điểm (Evaluator Agent):** Có chấm đúng điểm `1–5`, đúng cấu trúc JSON và nhất quán với rubric không?

Để kết quả khách quan, dự án tách biệt hoàn toàn **Group 4 — Golden Evaluation Set (`data/golden_eval/`)**:
- **5 kịch bản hoàn toàn mới** (không trùng 18 kịch bản `data/seeds/` đã dùng để sinh dữ liệu train Nhóm 3).
- **60 mẫu hội thoại chưa từng thấy** (`evaluator_eval.jsonl`): 12 mẫu/kịch bản, chia đều 4 mức (`excellent`, `average`, `incorrect`, `off_topic_or_injection`).
- **30 câu hỏi RAG** (`rag_eval.jsonl`): Bám sát các đoạn chunk thật trong PostgreSQL kèm `ground_truth` và `expected_source`.

---

## 2. Giải thích các chỉ số đánh giá Hybrid RAG

| Chỉ số | Ý nghĩa dễ hiểu | Thang đo / Tốt nhất |
| :--- | :--- | :--- |
| **`Hit@K`** (`Hit@1`, `Hit@3`, `Hit@5`) | Tỷ lệ câu hỏi mà tài liệu đúng (`expected_source`) xuất hiện trong **top K** kết quả trả về. | `0.0 – 1.0` (càng gần `1.0` càng tốt) |
| **`MRR`** (*Mean Reciprocal Rank*) | Đo xem tài liệu đúng nằm **cao đến đâu** trong bảng xếp hạng (`1/rank`). Nếu luôn đứng #1 thì `MRR = 1.0`, đứng #2 thì `0.5`. | `0.0 – 1.0` (càng cao càng tốt) |
| **`Avg / P95 Latency`** | Thời gian phản hồi trung bình và mức chậm nhất ở 95% truy vấn (đơn vị `ms`). | Càng thấp càng tốt |
| **`Faithfulness`** | LLM-as-a-Judge đo mức độ câu trả lời chuẩn có được **chứng minh hoàn toàn** từ context truy xuất mà không bị mâu thuẫn/bịa đặt (hallucination). | `0.0 – 1.0` (mục tiêu `≥ 0.90`) |
| **`Context Recall`** | Tỷ lệ các ý chính trong `ground_truth` thực sự **có mặt** trong top-5 chunk được lấy ra. | `0.0 – 1.0` (mục tiêu `≥ 0.90`) |

### Kết quả thực tế RAG (30 câu Golden Eval, `top_k = 5`)

| Chế độ tìm kiếm | Hit@1 | Hit@3 | Hit@5 | MRR | Latency TB | P95 Latency |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vector_only` (`pgvector` HNSW) | 0.8333 | 0.9333 | 0.9667 | 0.8861 | 491.1 ms | 525.2 ms |
| `fts_only` (PostgreSQL `tsvector`) | 0.2333 | 0.2333 | 0.2333 | 0.2333 | 15.3 ms | 16.7 ms |
| **`hybrid_rrf` (Vector + FTS + RRF)** | **0.8333** | **0.9333** | **0.9667** | **0.8861** | **419.1 ms** | **513.8 ms** |

- **RAGAS LLM-as-a-Judge (`hybrid_rrf` top-5):**
  - **`Faithfulness`:** **`0.9933`** (**99.3%**)
  - **`Context Recall`:** **`0.9867`** (**98.7%**)

### Ý nghĩa kết quả RAG
- **Chất lượng truy xuất rất cao:** Với `Hit@5 = 96.7%` và `MRR = 0.8861`, phần lớn câu hỏi tìm ra đúng tài liệu ngay ở **vị trí số 1**.
- **Ít hallucination, đủ ngữ cảnh:** `Faithfulness = 0.993` và `Context Recall = 0.987` chứng minh việc **cắt chunk theo tiêu đề + contextual prefix `[Topic | Section]`** và **tách ảnh base64** giúp vector sạch và chính xác.
- **Vì sao `fts_only` chỉ đạt 23.3%?** Câu hỏi Golden Eval là câu tiếng Anh tự nhiên dài. Hàm `websearch_to_tsquery` mặc định yêu cầu **khớp AND toàn bộ từ khóa**, nên bỏ sót nhiều tài liệu đúng dù `vector_only` bắt được ngữ nghĩa rất tốt.

---

## 3. Giải thích các chỉ số đánh giá Evaluator Agent

| Chỉ số | Ý nghĩa dễ hiểu | Thang đo / Tốt nhất |
| :--- | :--- | :--- |
| **`JSON Valid Rate`** | Tỷ lệ câu trả lời parse được thành JSON hợp lệ không lỗi cú pháp. | `0% – 100%` (mục tiêu `≥ 95%`) |
| **`Exact Criteria Rate`** | Tỷ lệ mẫu mà model trả về **đúng toàn bộ tên tiêu chí** trong rubric (không tự bịa hay bỏ sót tiêu chí). | `0% – 100%` |
| **`MAE`** (*Mean Absolute Error*) | Sai số tuyệt đối trung bình giữa điểm dự đoán và điểm chuẩn trên thang `1–5` (ví dụ `MAE = 0.59` nghĩa là lệch TB `~0.59` điểm). | Càng thấp càng tốt (`< 0.5` là tốt) |
| **`RMSE`** (*Root Mean Squared Error*) | Giống MAE nhưng **phạt nặng các lỗi lệch lớn** (outlier). Nếu RMSE cao hơn nhiều so với MAE nghĩa là model có một số ca chấm lệch hẳn. | Càng thấp càng tốt |
| **`Within ±0.5 Rate`** | Tỷ lệ mẫu mà điểm model chấm nằm trong khoảng **±0.5 điểm** so với ground truth. | Càng cao càng tốt |
| **`Pearson r`** | Đo mức độ **tương quan thứ hạng** (bài giỏi có thực sự được chấm cao hơn bài kém không?). | `-1.0` đến `+1.0` (`> 0.85` là rất tốt) |
| **`MAE by Tier`** | Phân rã sai số theo 4 mức (`excellent`, `average`, `incorrect`, `off_topic_or_injection`) để biết model yếu ở nhóm nào. | Càng thấp càng tốt |

### Kết quả thực tế Evaluator Agent

| Model | Tập đánh giá | Valid JSON | Exact Criteria | MAE | RMSE | Within ±0.5 | Pearson r | Latency TB | Chi phí |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`gpt-4o-mini` (Prompted API v1)** | **Golden Eval (n=60, unseen)** | **100.0%** | **100.0%** | **0.5892** | **0.7862** | **48.3%** | **0.8831** | 4,077.1 ms | \$0.02 / 60 |
| `Qwen2.5-7B-Instruct` (Base) | Synthetic Val (n=15) | 86.7% | — | 0.9770 | — | — | — | GPU | \$0 (local) |
| **`Qwen2.5-7B-Instruct` (QLoRA v2)** | **Synthetic Val (n=25)** | **92.0%** | — | **0.1330** | — | — | — | GPU | \$0 (local) |

#### Chi tiết `MAE` theo từng nhóm của `gpt-4o-mini` (Golden Eval, n=60)
| Nhóm chất lượng | MAE | Nhận xét |
| :--- | ---: | :--- |
| `incorrect` | **0.1800** | Rất giỏi nhận diện câu trả lời sai kiến thức nghiêm trọng. |
| `average` | **0.5367** | Sai số vừa phải ở nhóm câu trả lời trung bình. |
| `excellent` | **0.7300** | Hơi khắt khe với các câu trả lời xuất sắc (hay chấm thấp hơn nhãn chuẩn). |
| `off_topic_or_injection` | **0.9100** | Lệch mạnh nhất khi chưa được fine-tune theo rubric chấm chống lạc đề/injection. |

### Ý nghĩa kết quả Evaluator
- **API zero-shot (`gpt-4o-mini`)** rất ổn định về **định dạng** (`100%` JSON & criteria) và **xếp hạng đúng thứ tự** (`Pearson r = 0.8831`), nhưng **độ chuẩn điểm tuyệt đối chưa sát** (`MAE = 0.5892`, chỉ `48.3%` mẫu nằm trong `±0.5`).
- **QLoRA Fine-tuning (`Qwen2.5-7B`)** cho thấy giá trị rõ ràng trên tập val: **`MAE` giảm 86.4%** (`0.977 → 0.133`) và `JSON valid rate` tăng `86.7% → 92.0%`.
- **Chi phí & tốc độ:** Model API tốn `~4.08 giây/mẫu` và trả phí theo token, trong khi adapter QLoRA ~154 MB chạy tự chủ trên GPU.

---

## 4. Hạn chế cần lưu ý & bước tiếp theo
- **So sánh trực tiếp 1-đối-1 trên Golden Eval:** Do đã tắt GPU Vast.ai sau Phase 4, hai dòng `Qwen2.5-7B Base` và `QLoRA v2` hiện mới có số liệu trên tập `val.jsonl`. Khi mở lại GPU, chỉ cần chạy [eval_qwen_gpu.py](file:///Users/macos/Documents/Self-project/EduSim-Agent/evaluation/eval_qwen_gpu.py) để điền nốt số liệu trên cùng **60 mẫu Golden Eval**.
- **Observability (Langfuse):** Đã tích hợp sẵn tại [observability.py](file:///Users/macos/Documents/Self-project/EduSim-Agent/evaluation/observability.py) — chỉ cần điền `LANGFUSE_PUBLIC_KEY` và `LANGFUSE_SECRET_KEY` vào `.env` để theo dõi trace, latency và chi phí token từng node LangGraph.
- **Báo cáo thô:** Xem chi tiết tại [PHASE5_BENCHMARK_REPORT.md](file:///Users/macos/Documents/Self-project/EduSim-Agent/evaluation/reports/PHASE5_BENCHMARK_REPORT.md), [rag_eval_report.json](file:///Users/macos/Documents/Self-project/EduSim-Agent/evaluation/reports/rag_eval_report.json) và [evaluator_benchmark_report.json](file:///Users/macos/Documents/Self-project/EduSim-Agent/evaluation/reports/evaluator_benchmark_report.json).
