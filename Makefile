demo:
	./run.sh demo
test:
	PYTHONPATH=src python3 -m unittest discover -s tests -v
build:
	python3 scripts/build_zipapp.py
