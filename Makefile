# finance-pipelines — local development. Needs: uv, docker.
PG_PORT ?= 55433
VENV    := .venv
PYTHON  := $(VENV)/bin/python
PP      := $(VENV)/bin/pp

# Throwaway Postgres + the same roles the cluster creates (see stack/src/finance).
export FINANCE_PG_HOST     ?= localhost
export FINANCE_PG_PORT     ?= $(PG_PORT)
export FINANCE_PG_USER     ?= postgres
export FINANCE_PG_PASSWORD ?= admin
export FINANCE_PG_ADMIN_USER ?= postgres
export FINANCE_PG_ADMIN_PASSWORD ?= admin
export FINANCE_PG_INGEST_USER ?= finance_ingest
export FINANCE_PG_INGEST_PASSWORD ?= i
export FINANCE_PG_TRANSFORM_USER ?= finance_transform
export FINANCE_PG_TRANSFORM_PASSWORD ?= t

.PHONY: help install generate check lint test test-integration pg-up pg-down image sync-payslips sync-bank sync-business sync-loans
help:
	@grep -E '^[a-z-]+:' Makefile | cut -d: -f1 | tr '\n' ' '; echo

install:                       ## venv + editable install
	uv venv --python 3.12 $(VENV) -q
	uv pip install -q --python $(PYTHON) -e ".[dev]"

generate:                      ## contracts -> generated/ddl + dbt/models/**/*.yml
	$(PP) generate

check: lint                    ## CI gate: contracts valid and generated files in sync
	$(PP) generate --check

lint:
	$(PP) lint

test:                          ## unit tests (no database)
	$(PYTHON) -m pytest -q -m "not integration"

pg-up:                         ## throwaway Postgres with the cluster's roles
	docker rm -f pp-pg >/dev/null 2>&1 || true
	docker run -d --name pp-pg -e POSTGRES_PASSWORD=$(FINANCE_PG_PASSWORD) -e POSTGRES_DB=finance -p $(PG_PORT):5432 postgres:17-alpine >/dev/null
	@until docker exec pp-pg pg_isready -U postgres -q; do sleep 1; done; sleep 2
	docker exec pp-pg psql -U postgres -d finance -q -c "create role finance_ingest login password 'i'; create role finance_transform login password 't'; create role finance_grafana login password 'g';"

pg-down:
	docker rm -f pp-pg

test-integration: pg-up        ## full suite against the throwaway Postgres
	$(PYTHON) -m pytest -q

image:                         ## local image build
	docker build -t finance-pipelines:dev .

# The cluster nodes may not mount the Synology `homes` share (it is exported to the laptops only), so the
# payslip archive is mirrored into the apps share, which they do mount (read-only subPath finance/payslips).
PAYSLIPS_SRC ?= $(HOME)/nfs/homes/$(USER)/bulletins-de-salaire/
PAYSLIPS_DST ?= $(HOME)/nfs/kubernetes/apps/finance/payslips/
sync-payslips:                 ## mirror new payslip PDFs to where the cluster reads them (add-only, no deletes)
	mkdir -p $(PAYSLIPS_DST)
	rsync -rt --exclude '._*' --exclude '@eaDir' --exclude '.DS_Store' --itemize-changes $(PAYSLIPS_SRC) $(PAYSLIPS_DST)
	# world-readable: the pipeline pod runs as uid 10001 (macOS rsync has no --chmod)
	find $(PAYSLIPS_DST) -name '._*' -delete   # AppleDouble files the macOS NFS client leaves behind
	find $(PAYSLIPS_DST) -type d -exec chmod 755 {} +
	find $(PAYSLIPS_DST) -type f -exec chmod 644 {} +

# Same story for the bank statements and the private accounts.yaml / rules.yaml / overrides.csv.
BANK_SRC ?= $(HOME)/nfs/homes/$(USER)/bank-statements/
BANK_DST ?= $(HOME)/nfs/kubernetes/apps/finance/bank-statements/
sync-bank:                     ## mirror new statements + accounts.yaml/rules.yaml/overrides.csv where the cluster reads them
	mkdir -p $(BANK_DST)
	rsync -rt --exclude '._*' --exclude '@eaDir' --exclude '.DS_Store' --itemize-changes $(BANK_SRC) $(BANK_DST)
	find $(BANK_DST) -name '._*' -delete
	find $(BANK_DST) -type d -exec chmod 755 {} +
	find $(BANK_DST) -type f -exec chmod 644 {} +

# Micro-entrepreneur documents, mirrored like the payslips. One folder per business under BUSINESS_DST (named after
# `folder:` in business.yaml, which lives at BUSINESS_DST/business.yaml and is edited there, not synced).
BUSINESS_PERSON ?=
BUSINESS_SRC ?= $(HOME)/nfs/homes/$(BUSINESS_PERSON)/revenus/
BUSINESS_DST ?= $(HOME)/nfs/kubernetes/apps/finance/business/
sync-business:                 ## mirror new invoices / URSSAF PDFs to where the cluster reads them (add-only)
	@test -n "$(BUSINESS_PERSON)" || { echo "usage: make sync-business BUSINESS_PERSON=<login>"; exit 1; }
	mkdir -p $(BUSINESS_DST)$(BUSINESS_PERSON)
	rsync -rt --exclude '._*' --exclude '@eaDir' --exclude '.DS_Store' --itemize-changes $(BUSINESS_SRC) $(BUSINESS_DST)$(BUSINESS_PERSON)/

# Only loans.yaml: the loan papers next to it are never read by the pipeline, so they stay out of the share.
LOANS_SRC ?= $(HOME)/nfs/homes/$(USER)/loans/loans.yaml
LOANS_DST ?= $(HOME)/nfs/kubernetes/apps/finance/loans/
sync-loans:                    ## copy loans.yaml to where the cluster reads it
	mkdir -p $(LOANS_DST)
	cp $(LOANS_SRC) $(LOANS_DST)loans.yaml
	chmod 755 $(LOANS_DST) && chmod 644 $(LOANS_DST)loans.yaml
	find $(LOANS_DST) -name '._*' -delete
