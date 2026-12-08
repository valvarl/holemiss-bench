.PHONY: install test plan smoke exp1-smoke exp2-smoke exp3-smoke clean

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

clean:
	rm -rf runs .pytest_cache .ruff_cache
