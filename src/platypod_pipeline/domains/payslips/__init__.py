"""Payslip extraction: PDF -> words -> layout-specific parser -> raw summary + lines."""

# Bump on any parser change; the payslips CronJob re-parses files stored by an older version.
# 1.1.0: a minus sign in front of a thousands-grouped amount (`- 1 045,67`) was dropped.
# 1.2.0: a variant of the modern template (period as "Du dd/mm/yyyy au dd/mm/yyyy", employee header block repeated on
#        continuation pages, rotated margin glyphs at a new x).
# 1.3.0: the "signed" layout.
# 1.3.1: layout names only; bumped so that stored files pick them up.
PARSER_VERSION = "1.3.1"
