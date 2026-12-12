"""Catalog service layer: write-side business logic, called explicitly from API and
management-command code -- never from a signal (the repo's naming and layering rules
keep these dependencies visible at the call site)."""
