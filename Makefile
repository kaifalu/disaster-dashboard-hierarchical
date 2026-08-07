.PHONY: install run test smoke docker-build docker-run

install:
	python -m pip install -r requirements.txt

run:
	python app.py

test:
	python -m pytest -q

smoke:
	python scripts/smoke_test.py

docker-build:
	docker build -t disaster-dashboard:latest .

docker-run:
	docker run --rm -p 7860:10000 -e PORT=10000 disaster-dashboard:latest
