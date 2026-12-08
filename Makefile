.PHONY: install test plan smoke exp1-smoke exp2-smoke exp3-smoke figures figures-smoke clean

install:
	pip install -e ".[dev]"

test:
	python3 -m unittest discover -s tests -v

plan:
	python3 -m holemiss_bench plan --config experiments/exp1-slo-campaign/config.yaml

smoke:
	python3 -m holemiss_bench run --config experiments/exp1-slo-campaign/config.yaml --backend mock --matrix main --quick --out runs/exp1-smoke
	python3 -m holemiss_bench analyze runs/exp1-smoke

exp1-smoke:
	BACKEND=mock ./experiments/exp1-slo-campaign/run.sh --matrix main --quick --out runs/exp1-smoke
	./experiments/exp1-slo-campaign/analyze.sh runs/exp1-smoke

exp2-smoke:
	BACKEND=mock ./experiments/exp2-qualification/run.sh --quick --out runs/exp2-smoke

exp3-smoke:
	BACKEND=mock ./experiments/exp3-break-even/run.sh --quick --out runs/exp3-smoke
	./experiments/exp3-break-even/analyze.sh runs/exp3-smoke

figures:
	python3 -m holemiss_bench figures --input $(or $(RUN),tests/data/frozen-exp1) --out $(or $(OUT),figures)

figures-smoke:
	python3 -m holemiss_bench figures --input tests/data/frozen-exp1 --out figures/frozen-exp1

clean:
	rm -rf runs figures .pytest_cache .ruff_cache