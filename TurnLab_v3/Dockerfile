FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /lab
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY turnlab turnlab
COPY tests tests
COPY practice practice
# Inputs for offline tests and practice.wait_check. Include the classroom checkpoint only.
COPY course/*.md course/journey_exam.json course/
COPY docs/从点积到分组查询.md docs/
COPY infra/transpose.cu infra/gemm.cu infra/
COPY examples/page_model examples/page_model
COPY examples/prefix-edit-cpu.json examples/prefix-edit-mps.json examples/
COPY examples/tp-gloo.json examples/
COPY examples/prefix-ref.json examples/prefix-cpu.json examples/prefix-mps.json examples/
COPY examples/streams-cpu.json examples/streams-mps.json examples/
COPY examples/sync-cpu.json examples/sync-mps.json examples/
COPY examples/lease-cpu.json examples/lease-mps.json examples/
COPY examples/receipts.json examples/position.json examples/sdpa-cpu.json examples/sdpa-mps.json examples/
COPY examples/journey.json examples/dispatch.json examples/retention.json examples/intervention.json examples/
CMD ["python","-m","turnlab"]
