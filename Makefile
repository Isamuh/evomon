# Makefile para Evomon

.PHONY: help install install-dev lint format test clean run

help:
	@echo "Comandos disponíveis:"
	@echo "  make install       - Instala dependências"
	@echo "  make install-dev   - Instala dependências + ferramentas de dev"
	@echo "  make lint          - Executa linters (flake8, mypy)"
	@echo "  make format        - Formata código (black, isort)"
	@echo "  make test          - Executa testes"
	@echo "  make clean         - Remove arquivos temporários"
	@echo "  make run           - Executa o programa"
	@echo "  make help          - Mostra esta mensagem"

install:
	pip install -r requirements.txt

install-dev:
	pip install -r requirements.txt
	pip install flake8 mypy black isort pytest pytest-cov

lint:
	flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics
	flake8 . --count --exit-zero --max-complexity=10 --max-line-length=127 --statistics
	@echo "✓ Linting concluído!"

format:
	black . --line-length 120
	isort . --profile black --line-length 120
	@echo "✓ Formatação concluída!"

test:
	pytest -v --cov=. --cov-report=html
	@echo "✓ Testes concluídos! Relatório: htmlcov/index.html"

clean:
	find . -type d -name __pycache__ -exec rm -r {} +
	find . -type f -name "*.pyc" -delete
	find . -type f -name "*.pyo" -delete
	find . -type f -name "*.egg-info" -exec rm -r {} +
	rm -rf build/ dist/ .pytest_cache/ .mypy_cache/ .coverage htmlcov/
	@echo "✓ Limpeza concluída!"

run:
	python perseguicao.py

.DEFAULT_GOAL := help
