"""Groups SEC industry codes into a small set of sectors.

EDGAR gives every company one four-digit Standard Industrial Classification (SIC) code.
The codes and their titles are the SEC's:
https://www.sec.gov/search-filings/standard-industrial-classification-sic-code-list

The grouping below is this project's own. It is not GICS or any other licensed scheme, so
a company's sector can differ from what a broker or an index provider shows.
"""

from enum import StrEnum


class Sector(StrEnum):
    COMMUNICATION = "Communication"
    CONSUMER_DISCRETIONARY = "Consumer Discretionary"
    CONSUMER_STAPLES = "Consumer Staples"
    ENERGY = "Energy"
    FINANCIALS = "Financials"
    HEALTH_CARE = "Health Care"
    INDUSTRIALS = "Industrials"
    MATERIALS = "Materials"
    REAL_ESTATE = "Real Estate"
    TECHNOLOGY = "Technology"
    UTILITIES = "Utilities"


SIC_RANGES: tuple[tuple[int, int, Sector], ...] = (
    (100, 299, Sector.CONSUMER_STAPLES),  # crops and livestock
    (1000, 1099, Sector.MATERIALS),  # metal mining
    (1200, 1399, Sector.ENERGY),  # coal, oil and gas
    (1400, 1499, Sector.MATERIALS),  # other mining
    (1520, 1539, Sector.CONSUMER_DISCRETIONARY),  # home building
    (1540, 1799, Sector.INDUSTRIALS),  # other construction
    (2000, 2199, Sector.CONSUMER_STAPLES),  # food, drink and tobacco
    (2200, 2399, Sector.CONSUMER_DISCRETIONARY),  # textiles and clothing
    (2400, 2449, Sector.MATERIALS),  # lumber
    (2450, 2519, Sector.CONSUMER_DISCRETIONARY),  # mobile homes, household furniture
    (2520, 2599, Sector.INDUSTRIALS),  # office furniture and fixtures
    (2600, 2699, Sector.MATERIALS),  # paper and packaging
    (2700, 2749, Sector.COMMUNICATION),  # publishing
    (2750, 2799, Sector.INDUSTRIALS),  # commercial printing
    (2800, 2829, Sector.MATERIALS),  # chemicals and plastics
    (2833, 2836, Sector.HEALTH_CARE),  # drugs, diagnostics and biological products
    (2840, 2844, Sector.CONSUMER_STAPLES),  # soap, cosmetics and toiletries
    (2850, 2899, Sector.MATERIALS),  # paint, farm and other chemicals
    (2900, 2949, Sector.ENERGY),  # petroleum refining
    (2950, 2959, Sector.MATERIALS),  # asphalt and roofing
    (2990, 2999, Sector.ENERGY),  # other petroleum and coal products
    (3000, 3029, Sector.CONSUMER_DISCRETIONARY),  # tires and rubber footwear
    (3050, 3099, Sector.MATERIALS),  # rubber and plastic products
    (3100, 3199, Sector.CONSUMER_DISCRETIONARY),  # leather and footwear
    (3200, 3399, Sector.MATERIALS),  # glass, cement and metals
    (3410, 3412, Sector.MATERIALS),  # metal cans and containers
    (3420, 3532, Sector.INDUSTRIALS),  # metal products and machinery
    (3533, 3533, Sector.ENERGY),  # oil and gas field equipment
    (3534, 3569, Sector.INDUSTRIALS),  # machinery
    (3570, 3579, Sector.TECHNOLOGY),  # computers and office machines
    (3580, 3629, Sector.INDUSTRIALS),  # cooling and electrical equipment
    (3630, 3639, Sector.CONSUMER_DISCRETIONARY),  # household appliances
    (3640, 3649, Sector.INDUSTRIALS),  # lighting and wiring
    (3650, 3659, Sector.CONSUMER_DISCRETIONARY),  # home audio and video
    (3660, 3679, Sector.TECHNOLOGY),  # communications equipment, semiconductors
    (3690, 3699, Sector.INDUSTRIALS),  # other electrical equipment
    (3710, 3719, Sector.CONSUMER_DISCRETIONARY),  # motor vehicles and parts
    (3720, 3749, Sector.INDUSTRIALS),  # aircraft, ships and railroad equipment
    (3750, 3759, Sector.CONSUMER_DISCRETIONARY),  # motorcycles and bicycles
    (3760, 3769, Sector.INDUSTRIALS),  # missiles and space vehicles
    (3812, 3812, Sector.INDUSTRIALS),  # navigation and defense systems
    (3820, 3825, Sector.TECHNOLOGY),  # measuring and control instruments
    (3826, 3826, Sector.HEALTH_CARE),  # laboratory instruments
    (3827, 3829, Sector.TECHNOLOGY),  # optical and other instruments
    (3841, 3851, Sector.HEALTH_CARE),  # medical devices and eye care
    (3860, 3873, Sector.CONSUMER_DISCRETIONARY),  # cameras and watches
    (3910, 3949, Sector.CONSUMER_DISCRETIONARY),  # jewelry, toys and sports goods
    (4000, 4599, Sector.INDUSTRIALS),  # rail, trucking, shipping and airlines
    (4610, 4619, Sector.ENERGY),  # oil pipelines
    (4700, 4799, Sector.INDUSTRIALS),  # freight and transport services
    (4810, 4899, Sector.COMMUNICATION),  # telephone, broadcasting and cable
    (4900, 4919, Sector.UTILITIES),  # electricity and general utilities
    (4922, 4922, Sector.ENERGY),  # natural gas transmission
    (4923, 4949, Sector.UTILITIES),  # gas, combined and water utilities
    (4950, 4959, Sector.INDUSTRIALS),  # waste services
    (4960, 4991, Sector.UTILITIES),  # steam and cogeneration
    (5010, 5029, Sector.CONSUMER_DISCRETIONARY),  # wholesale car parts and furniture
    (5030, 5044, Sector.INDUSTRIALS),  # wholesale building and office supplies
    (5045, 5045, Sector.TECHNOLOGY),  # wholesale computers and software
    (5047, 5047, Sector.HEALTH_CARE),  # wholesale medical supplies
    (5050, 5059, Sector.MATERIALS),  # wholesale metals
    (5063, 5063, Sector.INDUSTRIALS),  # wholesale electrical equipment
    (5064, 5064, Sector.CONSUMER_DISCRETIONARY),  # wholesale appliances
    (5065, 5065, Sector.TECHNOLOGY),  # wholesale electronic parts
    (5070, 5089, Sector.INDUSTRIALS),  # wholesale hardware and machinery
    (5094, 5094, Sector.CONSUMER_DISCRETIONARY),  # wholesale jewelry
    (5110, 5119, Sector.INDUSTRIALS),  # wholesale paper
    (5122, 5122, Sector.HEALTH_CARE),  # wholesale drugs
    (5130, 5139, Sector.CONSUMER_DISCRETIONARY),  # wholesale clothing
    (5140, 5159, Sector.CONSUMER_STAPLES),  # wholesale food and farm products
    (5160, 5169, Sector.MATERIALS),  # wholesale chemicals
    (5170, 5179, Sector.ENERGY),  # wholesale petroleum
    (5180, 5189, Sector.CONSUMER_STAPLES),  # wholesale beer, wine and spirits
    (5200, 5299, Sector.CONSUMER_DISCRETIONARY),  # building and garden stores
    (5300, 5399, Sector.CONSUMER_STAPLES),  # department, variety and warehouse stores
    (5400, 5499, Sector.CONSUMER_STAPLES),  # food stores
    (5500, 5899, Sector.CONSUMER_DISCRETIONARY),  # cars, clothing, furniture and restaurants
    (5912, 5912, Sector.CONSUMER_STAPLES),  # drug stores
    (5940, 5990, Sector.CONSUMER_DISCRETIONARY),  # other stores, catalogs and online shops
    (6000, 6179, Sector.FINANCIALS),  # banks and lenders
    (6199, 6219, Sector.FINANCIALS),  # finance services, brokers and dealers
    (6280, 6289, Sector.FINANCIALS),  # investment advice and exchange services
    (6300, 6323, Sector.FINANCIALS),  # life and accident insurance
    (6324, 6324, Sector.HEALTH_CARE),  # hospital and medical plans
    (6325, 6499, Sector.FINANCIALS),  # other insurance and insurance agents
    (6500, 6599, Sector.REAL_ESTATE),  # property owners, agents and developers
    (6792, 6792, Sector.ENERGY),  # oil royalties
    (6795, 6795, Sector.MATERIALS),  # mineral royalties
    (6798, 6798, Sector.REAL_ESTATE),  # real estate investment trusts
    (7000, 7299, Sector.CONSUMER_DISCRETIONARY),  # hotels and personal services
    (7310, 7319, Sector.COMMUNICATION),  # advertising
    (7320, 7369, Sector.INDUSTRIALS),  # credit reports, rental and staffing
    (7370, 7379, Sector.TECHNOLOGY),  # software and data processing
    (7381, 7381, Sector.INDUSTRIALS),  # security services
    (7500, 7599, Sector.CONSUMER_DISCRETIONARY),  # car rental and repair
    (7800, 7849, Sector.COMMUNICATION),  # film and video
    (7900, 7999, Sector.CONSUMER_DISCRETIONARY),  # leisure and gambling
    (8000, 8099, Sector.HEALTH_CARE),  # hospitals, labs and clinics
    (8200, 8399, Sector.CONSUMER_DISCRETIONARY),  # education and child care
    (8711, 8719, Sector.INDUSTRIALS),  # engineering and accounting
    (8731, 8731, Sector.HEALTH_CARE),  # commercial research, mostly drug development
    (8734, 8744, Sector.INDUSTRIALS),  # testing, management and consulting
)
"""First code, last code and sector, in order and without overlaps.

A code outside every range has no sector. Some are left out on purpose, because their
title does not say what the company does: 3990, 7380 and 7389 (miscellaneous), 6189
(asset-backed securities), 6221 (commodity brokers, which includes commodity funds), 6770
(blank check companies), 6794 (patent owners), 6799 (other investors), 8880 (depositary
receipts), 8888 (foreign governments) and 9995 (no operations).
"""


def sector_for(sic: int | None) -> Sector | None:
    """The sector for a SIC code, or None when the code does not settle it."""
    if sic is None:
        return None
    return next((sector for first, last, sector in SIC_RANGES if first <= sic <= last), None)
