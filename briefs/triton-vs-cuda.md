# 論点ブリーフ：2026年のGPUカーネル最適化 — Triton で十分か、CUDA C++ / CuTe / PTX に降りるべきか

## 背景（2026年時点）
- Triton 3.x や torch.compile の成熟により、融合カーネル（Softmax、LayerNorm、RMSNorm、マスク後処理など）の多くは Python ベースの Triton で実用速度（メモリ帯域律速の80〜95%）に到達できるようになった。
- 一方で Blackwell（sm_120 / RTX 5070 等のコンシューマーGPU、共有メモリ上限 101,376 B）や MoE・FP8/NVFP4 量子化・超低遅延エッジ推論の現場では、Triton の自動スケジューリングによるレジスタスピル、Shared Memory 超過（OutOfResources）、ワープ特化・TMA 制御の限界が依然として問題になる。

## 議論してほしい具体的な問い
1. 実務の GPU 最適化において「Triton で止めるべき領域」と「CUDA C++ / CUTLASS / CuTe / PTX に降りないと絶対に出ない領域」の明確な境界線は何か？
2. AI コーディングエージェント（Gemini / Claude / GPT）にカーネルを書かせる時代、Triton と CUDA C++ の生産性・正確性検証（bit一致・Nsight Compute・SASS確認）の優劣はどう変わったか？
3. 限られた開発工数（1〜2週間）で推論パイプラインを高速化するとき、最初に踏むべき決定論的チェックリスト（CUDA Graph、起動数削減、メモリ帯域、量子化、自作カーネルの優先順位）はどうあるべきか？
