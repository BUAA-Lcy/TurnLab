PYTHON ?= python3
.PHONY: test demo lite verify guide practice diagnose extensions

test:
	$(PYTHON) -m unittest discover -s tests -v

demo:
	$(PYTHON) -m turnlab

lite:
	$(PYTHON) -m turnlab --lite

practice:
	$(PYTHON) -m practice.check --solution
	$(PYTHON) -m practice.oracle --solution
	$(PYTHON) -m practice.tensor_check --solution
	$(PYTHON) -m practice.tp_check --solution
	$(PYTHON) -m practice.axes_check --solution
	$(PYTHON) -m practice.tile_check --solution --extra
	$(PYTHON) -m practice.batch_check --solution --trials 5000
	$(PYTHON) -m practice.greedy_check --solution --trials 5000 --weights examples/page_model/model.npz
	$(PYTHON) -m practice.warp_check --solution
	$(PYTHON) -m practice.gemm_check --solution
	$(PYTHON) -m practice.roof_check --solution --extra
	$(PYTHON) -m practice.stream_check --solution
	$(PYTHON) -m practice.wait_check --solution
	$(PYTHON) -m practice.lease_check --solution --trials 5000
	$(PYTHON) -m practice.dependency_check --solution --trials 5000
	$(PYTHON) -m practice.page_check --solution --trials 6000
	$(PYTHON) -m practice.book_check --solution --trials 2000

diagnose:
	$(PYTHON) -m turnlab.diagnose --verify

extensions:
	$(PYTHON) -m turnlab.extensions_lab all

verify: test practice diagnose extensions
	$(PYTHON) -m turnlab.tp --verify
	$(PYTHON) -m turnlab.tp_run --verify
	$(PYTHON) -m turnlab.axes --verify
	$(PYTHON) -m turnlab.prefill --verify
	$(PYTHON) -m turnlab.batching --check
	$(PYTHON) -m turnlab.page_eval --verify
	$(PYTHON) -m turnlab.page_device --check
	$(PYTHON) -m turnlab.prefix_plan --verify
	$(PYTHON) -m turnlab.prefix_bench --verify
	$(PYTHON) -m turnlab.prefix_edit --verify
	$(PYTHON) -m turnlab.position --verify examples/position.json
	$(PYTHON) -m turnlab.receipts --verify examples/receipts.json
	$(PYTHON) -m turnlab.commit_race --verify
	$(PYTHON) -m turnlab.lease --verify
	$(PYTHON) -m turnlab.streams --verify
	$(PYTHON) -m turnlab.stream_device --read examples/streams-cpu.json
	$(PYTHON) -m turnlab.stream_device --read examples/streams-mps.json
	$(PYTHON) -m turnlab.sync_model --verify
	$(PYTHON) -m turnlab.sync_bench --read examples/sync-cpu.json
	$(PYTHON) -m turnlab.sync_bench --read examples/sync-mps.json
	$(PYTHON) -m turnlab.lease_device --read examples/lease-cpu.json
	$(PYTHON) -m turnlab.lease_device --read examples/lease-mps.json
	$(PYTHON) -m turnlab.gemm verify
	$(PYTHON) -m unittest tools.test_catalog tools.test_roadmap -v
	$(PYTHON) tools/verify.py
	bash -n infra/vllm.sh

guide:
	$(PYTHON) tools/roadmap.py
	$(PYTHON) tools/build_guide.py
	$(PYTHON) tools/build_phone.py
