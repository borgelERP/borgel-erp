"""Cost groups 01-30 become the Moss/DATEV project cost accounts 3201-3231."""

from borgel_erp.borgel_kalkulation.setup import install_cost_groups


def execute():
	install_cost_groups()
