import csv
import io
import json
import math
import operator
import os
import re
import tempfile
from urllib.request import Request, urlopen

import pandas as pd
import pydeck as pdk
import streamlit as st

# import datetime
# import tracemalloc
# from altair.vegalite.v4.schema.core import Axis
# from ladybug.epw import EPW


MAPBOX_STREETS = "mapbox://styles/mapbox/streets-v11"
WEATHER_MAP_CSS = """
<style>
section[data-testid="stSidebar"] {
    min-width: 350px !important;
    width: 350px !important;
}
section[data-testid="stSidebar"] > div:first-child {
    width: 350px !important;
}
div[data-testid="stDeckGlJsonChart"] {
    cursor: grab;
}
div[data-testid="stDeckGlJsonChart"] div[style*="cursor: grab"],
div[data-testid="stDeckGlJsonChart"] canvas {
    cursor: grab !important;
}
div[data-testid="stDeckGlJsonChart"] div[style*="cursor: grabbing"] {
    cursor: grabbing !important;
}
div[data-testid="stDeckGlJsonChart"]:has(.deck-tooltip[style*="display: block"])
    div[style*="cursor:"],
div[data-testid="stDeckGlJsonChart"]:has(.deck-tooltip[style*="display: block"])
    canvas {
    cursor: pointer !important;
}
</style>
"""


def _decode_epw_text(data: bytes) -> str:
    """Decode UTF-8 EPW data, falling back to legacy Windows-1252."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252")


def _weather_basemap_kwargs() -> dict:
    """Use Mapbox Streets when configured, otherwise token-free Carto Light."""
    token = (
        os.getenv("PYCLIM_MAPBOX_TOKEN", "").strip()
        or os.getenv("MAPBOX_API_KEY", "").strip()
    )
    if token:
        return {
            "map_provider": "mapbox",
            "map_style": MAPBOX_STREETS,
            "api_keys": {"mapbox": token},
        }
    return {"map_provider": "carto", "map_style": pdk.map_styles.CARTO_LIGHT}


# -*- coding: utf-8 -*-
# General naming convention:
# func(): methods to be called by user
# _func(): subsequent assisting methods called by system
class EPWHelper:
    def __init__(self):
        self.headers = {}
        self.dataframe = pd.DataFrame()
        self.lat = None
        self.lng = None
        self.timezone = None

        self.sort_list = "by distance from target site:"
        self.filter_list = "hierarchically by region:"
        self.file_name = {}
        self.default_lat = 53.4
        self.default_lon = -1.5
        self.country_codes = {
            "AFG": "Afghanistan",
            "ALA": "Åland Islands",
            "ALB": "Albania",
            "DZA": "Algeria",
            "ASM": "American Samoa",
            "AND": "Andorra",
            "AGO": "Angola",
            "AIA": "Anguilla",
            "ATA": "Antarctica",
            "ATG": "Antigua and Barbuda",
            "ARG": "Argentina",
            "ARM": "Armenia",
            "ABW": "Aruba",
            "AUS": "Australia",
            "AUT": "Austria",
            "AZE": "Azerbaijan",
            "BHS": "Bahamas",
            "BHR": "Bahrain",
            "BGD": "Bangladesh",
            "BRB": "Barbados",
            "BLR": "Belarus",
            "BEL": "Belgium",
            "BLZ": "Belize",
            "BEN": "Benin",
            "BMU": "Bermuda",
            "BTN": "Bhutan",
            "BOL": "Bolivia, Plurinational State of",
            "BIH": "Bosnia and Herzegovina",
            "BWA": "Botswana",
            "BVT": "Bouvet Island",
            "BRA": "Brazil",
            "IOT": "British Indian Ocean Territory",
            "BRN": "Brunei Darussalam",
            "BGR": "Bulgaria",
            "BFA": "Burkina Faso",
            "BDI": "Burundi",
            "KHM": "Cambodia",
            "CMR": "Cameroon",
            "CAN": "Canada",
            "CPV": "Cape Verde",
            "CYM": "Cayman Islands",
            "CAF": "Central African Republic",
            "TCD": "Chad",
            "CHL": "Chile",
            "CHN": "China",
            "CXR": "Christmas Island",
            "CCK": "Cocos (Keeling) Islands",
            "COL": "Colombia",
            "COM": "Comoros",
            "COG": "Congo",
            "COD": "Congo, the Democratic Republic of the",
            "COK": "Cook Islands",
            "CRI": "Costa Rica",
            "CIV": "Côte d'Ivoire",
            "HRV": "Croatia",
            "CUB": "Cuba",
            "CYP": "Cyprus",
            "CZE": "Czech Republic",
            "DNK": "Denmark",
            "DJI": "Djibouti",
            "DMA": "Dominica",
            "DOM": "Dominican Republic",
            "ECU": "Ecuador",
            "EGY": "Egypt",
            "SLV": "El Salvador",
            "GNQ": "Equatorial Guinea",
            "ERI": "Eritrea",
            "EST": "Estonia",
            "ETH": "Ethiopia",
            "FLK": "Falkland Islands (Malvinas)",
            "FRO": "Faroe Islands",
            "FJI": "Fiji",
            "FIN": "Finland",
            "FRA": "France",
            "GUF": "French Guiana",
            "PYF": "French Polynesia",
            "ATF": "French Southern Territories",
            "GAB": "Gabon",
            "GMB": "Gambia",
            "GEO": "Georgia",
            "DEU": "Germany",
            "GHA": "Ghana",
            "GIB": "Gibraltar",
            "GRC": "Greece",
            "GRL": "Greenland",
            "GRD": "Grenada",
            "GLP": "Guadeloupe",
            "GUM": "Guam",
            "GTM": "Guatemala",
            "GGY": "Guernsey",
            "GIN": "Guinea",
            "GNB": "Guinea-Bissau",
            "GUY": "Guyana",
            "HTI": "Haiti",
            "HMD": "Heard Island and McDonald Islands",
            "VAT": "Holy See (Vatican City State)",
            "HND": "Honduras",
            "HKG": "Hong Kong",
            "HUN": "Hungary",
            "ISL": "Iceland",
            "IND": "India",
            "IDN": "Indonesia",
            "IRN": "Iran, Islamic Republic of",
            "IRQ": "Iraq",
            "IRL": "Ireland",
            "IMN": "Isle of Man",
            "ISR": "Israel",
            "ITA": "Italy",
            "JAM": "Jamaica",
            "JPN": "Japan",
            "JEY": "Jersey",
            "JOR": "Jordan",
            "KAZ": "Kazakhstan",
            "KEN": "Kenya",
            "KIR": "Kiribati",
            "PRK": "Korea, Democratic People's Republic of",
            "KOR": "Korea, Republic of",
            "KWT": "Kuwait",
            "KGZ": "Kyrgyzstan",
            "LAO": "Lao People's Democratic Republic",
            "LVA": "Latvia",
            "LBN": "Lebanon",
            "LSO": "Lesotho",
            "LBR": "Liberia",
            "LBY": "Libyan Arab Jamahiriya",
            "LIE": "Liechtenstein",
            "LTU": "Lithuania",
            "LUX": "Luxembourg",
            "MAC": "Macao",
            "MKD": "Macedonia, the former Yugoslav Republic of",
            "MDG": "Madagascar",
            "MWI": "Malawi",
            "MYS": "Malaysia",
            "MDV": "Maldives",
            "MLI": "Mali",
            "MLT": "Malta",
            "MHL": "Marshall Islands",
            "MTQ": "Martinique",
            "MRT": "Mauritania",
            "MUS": "Mauritius",
            "MYT": "Mayotte",
            "MEX": "Mexico",
            "FSM": "Micronesia, Federated States of",
            "MDA": "Moldova, Republic of",
            "MCO": "Monaco",
            "MNG": "Mongolia",
            "MNE": "Montenegro",
            "MSR": "Montserrat",
            "MAR": "Morocco",
            "MOZ": "Mozambique",
            "MMR": "Myanmar",
            "NAM": "Namibia",
            "NRU": "Nauru",
            "NPL": "Nepal",
            "NLD": "Netherlands",
            "ANT": "Netherlands Antilles",
            "NCL": "New Caledonia",
            "NZL": "New Zealand",
            "NIC": "Nicaragua",
            "NER": "Niger",
            "NGA": "Nigeria",
            "NIU": "Niue",
            "NFK": "Norfolk Island",
            "MNP": "Northern Mariana Islands",
            "NOR": "Norway",
            "OMN": "Oman",
            "PAK": "Pakistan",
            "PLW": "Palau",
            "PSE": "Palestinian Territory, Occupied",
            "PAN": "Panama",
            "PNG": "Papua New Guinea",
            "PRY": "Paraguay",
            "PER": "Peru",
            "PHL": "Philippines",
            "PCN": "Pitcairn",
            "POL": "Poland",
            "PRT": "Portugal",
            "PRI": "Puerto Rico",
            "QAT": "Qatar",
            "REU": "Réunion",
            "ROU": "Romania",
            "RUS": "Russian Federation",
            "RWA": "Rwanda",
            "BLM": "Saint Barthélemy",
            "SHN": "Saint Helena, Ascension and Tristan da Cunha",
            "KNA": "Saint Kitts and Nevis",
            "LCA": "Saint Lucia",
            "MAF": "Saint Martin (French part)",
            "SPM": "Saint Pierre and Miquelon",
            "VCT": "Saint Vincent and the Grenadines",
            "WSM": "Samoa",
            "SMR": "San Marino",
            "STP": "Sao Tome and Principe",
            "SAU": "Saudi Arabia",
            "SEN": "Senegal",
            "SRB": "Serbia",
            "SYC": "Seychelles",
            "SLE": "Sierra Leone",
            "SGP": "Singapore",
            "SVK": "Slovakia",
            "SVN": "Slovenia",
            "SLB": "Solomon Islands",
            "SOM": "Somalia",
            "ZAF": "South Africa",
            "SGS": "South Georgia and the South Sandwich Islands",
            "ESP": "Spain",
            "LKA": "Sri Lanka",
            "SDN": "Sudan",
            "SUR": "Suriname",
            "SJM": "Svalbard and Jan Mayen",
            "SWZ": "Swaziland",
            "SWE": "Sweden",
            "CHE": "Switzerland",
            "SYR": "Syrian Arab Republic",
            "TWN": "Taiwan, Province of China",
            "TJK": "Tajikistan",
            "TZA": "Tanzania, United Republic of",
            "THA": "Thailand",
            "TLS": "Timor-Leste",
            "TGO": "Togo",
            "TKL": "Tokelau",
            "TON": "Tonga",
            "TTO": "Trinidad and Tobago",
            "TUN": "Tunisia",
            "TUR": "Turkey",
            "TKM": "Turkmenistan",
            "TCA": "Turks and Caicos Islands",
            "TUV": "Tuvalu",
            "UGA": "Uganda",
            "UKR": "Ukraine",
            "ARE": "United Arab Emirates",
            "GBR": "United Kingdom",
            "USA": "United States",
            "UMI": "United States Minor Outlying Islands",
            "URY": "Uruguay",
            "UZB": "Uzbekistan",
            "VUT": "Vanuatu",
            "VEN": "Venezuela, Bolivarian Republic of",
            "VNM": "Viet Nam",
            "VGB": "Virgin Islands, British",
            "VIR": "Virgin Islands, U.S.",
            "WLF": "Wallis and Futuna",
            "ESH": "Western Sahara",
            "YEM": "Yemen",
            "ZMB": "Zambia",
            "ZWE": "Zimbabwe",
        }
        self.state_codes = {
            "AB": "Alberta",
            "BC": "British Columbia",
            "MB": "Manitoba",
            "NB": "New Brunswick",
            "NF": "Newfoundland",
            "NT": "Northwest Territories",
            "NS": "Nova Scotia",
            "NU": "Nunavut",
            "ON": "Ontario",
            "PE": "Prince Edward Island",
            "PQ": "Quebec",
            "SK": "Saskatchewan",
            "YT": "Yukon",
            "AA": "Armed Forces America",
            "AE": "Armed Forces",
            "AK": "Alaska",
            "AL": "Alabama",
            "AP": "Armed Forces Pacific",
            "AR": "Arkansas",
            "AZ": "Arizona",
            "CA": "California",
            "CO": "Colorado",
            "CT": "Connecticut",
            "DC": "Washington DC",
            "DE": "Delaware",
            "FL": "Florida",
            "GA": "Georgia",
            "GU": "Guam",
            "HI": "Hawaii",
            "IA": "Iowa",
            "ID": "Idaho",
            "IL": "Illinois",
            "IN": "Indiana",
            "KS": "Kansas",
            "KY": "Kentucky",
            "LA": "Louisiana",
            "MA": "Massachusetts",
            "MD": "Maryland",
            "ME": "Maine",
            "MI": "Michigan",
            "MN": "Minnesota",
            "MO": "Missouri",
            "MS": "Mississippi",
            "MT": "Montana",
            "NC": "North Carolina",
            "ND": "North Dakota",
            "NE": "Nebraska",
            "NH": "New Hampshire",
            "NJ": "New Jersey",
            "NM": "New Mexico",
            "NV": "Nevada",
            "NY": "New York",
            "OH": "Ohio",
            "OK": "Oklahoma",
            "OR": "Oregon",
            "PA": "Pennsylvania",
            "PR": "Puerto Rico",
            "RI": "Rhode Island",
            "SC": "South Carolina",
            "SD": "South Dakota",
            "TN": "Tennessee",
            "TX": "Texas",
            "UT": "Utah",
            "VA": "Virginia",
            "VI": "Virgin Islands",
            "VT": "Vermont",
            "WA": "Washington",
            "WI": "Wisconsin",
            "WV": "West Virginia",
            "WY": "Wyoming",
        }
        self.weather_data_file_list = self._get_weather_data_file_list()
        self.weather_data_dropdown = None

    # XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
    # EPW Reader
    # XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX

    # This is the method (along with its subequent assisting methods) to read the epw file
    def read_epw_f(self, url):
        name = url[url.rfind("/") + 1 :]
        response = Request(url, headers={"User-Agent": "Magic Browser"})
        with tempfile.TemporaryDirectory() as tmpdirname:
            with open(tmpdirname + name, "wb") as f:
                f.write(urlopen(response).read())
                # data = EPW(tmpdirname+name)
                self._read(tmpdirname + name)
                f.close()

    def _read(self, fp):
        with open(fp, "rb") as epw_file:
            text = _decode_epw_text(epw_file.read())
        self.headers, self.lat, self.lng, self.timezone = self._read_headers(text)
        self.dataframe = self._read_data(text)

    def _read_headers(self, text):
        d = {}
        csvreader = csv.reader(io.StringIO(text), delimiter=",", quotechar='"')
        for row in csvreader:
            if row[0].isdigit():
                break
            else:
                d[row[0]] = row[1:]

        return (
            d,
            float(d["LOCATION"][5]),
            float(d["LOCATION"][6]),
            float(d["LOCATION"][7]),
        )

    def _read_data(self, text):
        names = [
            "Year",
            "Month",
            "Day",
            "Hour",
            "Minute",
            "Data Source and Uncertainty Flags",
            "Dry Bulb Temperature",
            "Dew Point Temperature",
            "Relative Humidity",
            "Atmospheric Station Pressure",
            "Extraterrestrial Horizontal Radiation",
            "Extraterrestrial Direct Normal Radiation",
            "Horizontal Infrared Radiation Intensity",
            "Global Horizontal Radiation",
            "Direct Normal Radiation",
            "Diffuse Horizontal Radiation",
            "Global Horizontal Illuminance",
            "Direct Normal Illuminance",
            "Diffuse Horizontal Illuminance",
            "Zenith Luminance",
            "Wind Direction",
            "Wind Speed",
            "Total Sky Cover",
            "Opaque Sky Cover (used if Horizontal IR Intensity missing)",
            "Visibility",
            "Ceiling Height",
            "Present Weather Observation",
            "Present Weather Codes",
            "Precipitable Water",
            "Aerosol Optical Depth",
            "Snow Depth",
            "Days Since Last Snowfall",
            "Albedo",
            "Liquid Precipitation Depth",
            "Liquid Precipitation Quantity",
        ]

        first_row = self._first_row_with_climate_data(text)
        df = pd.read_csv(
            io.StringIO(text),
            skiprows=first_row,
            header=None,
            names=names,
        )

        # filter out unwanted columns
        df = df[
            [
                # 'Year',
                "Month",
                "Day",
                "Hour",
                # 'Minute',
                # 'Data Source and Uncertainty Flags',
                "Dry Bulb Temperature",
                # 'Dew Point Temperature',
                "Relative Humidity",
                # 'Atmospheric Station Pressure',
                # 'Extraterrestrial Horizontal Radiation',
                # 'Extraterrestrial Direct Normal Radiation',
                # 'Horizontal Infrared Radiation Intensity',
                "Global Horizontal Radiation",
                # 'Direct Normal Radiation',
                "Diffuse Horizontal Radiation",
                # 'Global Horizontal Illuminance',
                # 'Direct Normal Illuminance',
                # 'Diffuse Horizontal Illuminance',
                # 'Zenith Luminance',
                "Wind Direction",
                "Wind Speed",
                # 'Total Sky Cover',
                # 'Opaque Sky Cover (used if Horizontal IR Intensity missing)',
                # 'Visibility',
                # 'Ceiling Height',
                # 'Present Weather Observation',
                # 'Present Weather Codes',
                # 'Precipitable Water',
                # 'Aerosol Optical Depth',
                # 'Snow Depth',
                # 'Days Since Last Snowfall',
                # 'Albedo',
                # 'Liquid Precipitation Depth',
                # 'Liquid Precipitation Quantity'
            ]
        ]
        return df

    def _first_row_with_climate_data(self, text):
        csvreader = csv.reader(io.StringIO(text), delimiter=",", quotechar='"')
        for i, row in enumerate(csvreader):
            if row[0].isdigit():
                break
        return i

    # XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
    # Weather Data File List Reader
    # XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX

    # The following methods
    # (
    # _get_db,
    # _sort_list_by_distance,
    # _get_db_df,
    #
    # )
    # are used for connecting to EnergyPlus
    #

    @staticmethod
    @st.cache_data
    def _get_db() -> dict:
        """
        Download and parse EnergyPlus JSON data.
        """
        # Connect to EnergyPlus
        response = urlopen(
            "https://github.com/NREL/EnergyPlus/raw/develop/weather/master.geojson"
        )
        data = json.loads(response.read().decode("utf8"))
        # script_dir = os.path.dirname(__file__) #<-- absolute dir the script is in
        # rel_path = "master.geojson"
        # abs_file_path = os.path.join(script_dir, rel_path)
        # with open(abs_file_path) as fp:
        #     data = json.loads(fp)

        return data

    # These methods (_calculate_d, _sort_list_by_distance) sort locations by euclidean distance
    def _calculate_distance(self, df_latlng, lat_or_lng, default_val):
        user_latlng = (
            st.session_state[lat_or_lng]
            if lat_or_lng in st.session_state
            else default_val
        )
        d1 = math.radians(user_latlng)
        d2 = df_latlng.astype(float).apply(math.radians)
        d3 = d2 - d1
        return d3, d2, d1

    def _sort_list_by_distance(self, df):
        dlat, lat2, lat1 = self._calculate_distance(
            df["lat"], "user_lat", self.default_lat
        )
        dlon, lon2, lon1 = self._calculate_distance(
            df["lon"], "user_lng", self.default_lon
        )

        a = ((dlat / 2).apply(math.sin) ** 2) + math.cos(lat1) * (
            lat2.apply(math.cos)
        ) * (dlon / 2).apply(math.sin) ** 2

        temp_df = pd.DataFrame()
        temp_df["a_sq"] = a.apply(math.sqrt)
        temp_df["one_minus_a_sq"] = (1 - a).apply(math.sqrt)
        temp_df["c"] = 2 * temp_df.apply(
            lambda x: math.atan2(x["a_sq"], x["one_minus_a_sq"]), axis=1
        )

        R = 6373.0
        df["distance"] = R * temp_df["c"]
        df = df.sort_values("distance")

        return df

    def _is_sort_by_distance(self):
        if "filter_option" in st.session_state:
            if st.session_state.filter_option == self.filter_list:
                return False
            # elif st.session_state.filter_option == self.sort_list:
            #     return True
        return True

    # This method converts the data object to a dataframe with columns like coordinates and epw file names;
    # it also sorts the dataframe according to the preferred order
    def _get_weather_data_file_list(self):
        data = self._get_db()
        weather_data_file_list = []
        for location in data["features"]:
            match = re.search(r'href=[\'"]?([^\'" >]+)', location["properties"]["epw"])
            if match:
                url = match.group(1)
                url_str = url.split("/")
                if len(url_str) == 7:
                    url_str = url_str[0:5] + [None] + url_str[5:7]
                url_str += [url]
                url_str += location["geometry"]["coordinates"]
                weather_data_file_list.append(url_str)

        weather_data_file_list = pd.DataFrame(weather_data_file_list)
        weather_data_file_list = weather_data_file_list.drop([0, 1, 2, 7], axis=1)
        weather_data_file_list = weather_data_file_list.rename(
            columns={
                3: "region",
                4: "country",
                5: "state",
                6: "title",
                8: "file_url",
                9: "lon",
                10: "lat",
            }
        )
        weather_data_file_list["title"] = weather_data_file_list["title"].apply(
            lambda x: " ".join(re.split(r"_|\.", str(x)))
        )

        weather_data_file_list = (
            self._sort_list_by_distance(weather_data_file_list)
            if self._is_sort_by_distance()
            else weather_data_file_list.sort_values(["region", "country", "state"])
        )

        return weather_data_file_list

    # XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
    # Advanced Search
    # XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX

    def advanced_search(self):
        expander = st.sidebar.expander(label="Weather Data Search")

        def _format_region(x):
            regions_str = x.split("_")
            for i in range(len(regions_str)):
                if regions_str[i] == "wmo":
                    regions_str[i] = regions_str[i].upper()
                elif regions_str[i] != "and":
                    regions_str[i] = regions_str[i].capitalize()
                else:
                    regions_str[i] = regions_str[i]
            x = " ".join(regions_str)
            return x

        def _format_country_or_state(x, match):
            try:
                x = f"{x} ({match[x]})"
            except KeyError:
                x = f"{x}"
            return x

        def _format_weather_data(x):
            try:
                if x["state"] is not None:
                    x = f"{x['title']} ({self.state_codes[x['state']]}, {self.country_codes[x['country']]})"
                else:
                    x = f"{x['title']} ({self.country_codes[x['country']]})"
            except KeyError:
                x = f"{x['title']}"
            return x

        def _format(x, filter=None):
            if x == "all":
                x = x.capitalize()
            elif filter == "region":
                x = _format_region(x)
            elif filter == "country":
                x = _format_country_or_state(x, self.country_codes)
            elif filter == "state":
                x = _format_country_or_state(x, self.state_codes)
            elif filter == "weather_data":
                x = _format_weather_data(x)
            return x

        with expander:
            st.radio(
                "Search",
                [self.sort_list, self.filter_list],
                key="filter_option",
                on_change=self._filter_settings_reset,
            )

            if "filter_option" in st.session_state:
                if st.session_state.filter_option == self.sort_list:
                    with st.form(key="advanced_search"):
                        st.number_input(
                            "Latitude", -90.0, 90.0, 53.4, 0.1, key="user_lat"
                        )
                        st.number_input(
                            "Longitude", -180.0, 180.0, -1.5, 0.1, key="user_lng"
                        )
                        st.form_submit_button(label="Submit")

                if st.session_state.filter_option == self.filter_list:
                    regions = self.weather_data_file_list["region"].unique()
                    regions = sorted(regions, key=lambda x: int(x[-1]))
                    regions_dropdown = ["all"]
                    regions_dropdown += regions

                    st.selectbox(
                        "Region",
                        regions_dropdown,
                        key="region",
                        format_func=lambda x: _format(x, "region"),
                    )

                    countries_filtered = self.weather_data_file_list.drop_duplicates(
                        ["region", "country"]
                    )
                    country_dropdown = countries_filtered["country"]
                    if "region" in st.session_state:
                        if st.session_state["region"] == "all":
                            country_dropdown = []
                        else:
                            country_dropdown = ["all"]
                            country_dropdown += countries_filtered[
                                countries_filtered["region"]
                                == st.session_state["region"]
                            ]["country"].to_list()

                    st.selectbox(
                        "Country",
                        country_dropdown,
                        key="country",
                        format_func=lambda x: _format(x, "country"),
                    )

                    states_filtered = self.weather_data_file_list.drop_duplicates(
                        ["country", "state"]
                    ).dropna()

                    state_dropdown = []
                    if "country" in st.session_state:
                        if st.session_state["country"] == "all":
                            state_dropdown = []
                        elif st.session_state["country"] is None:
                            state_dropdown = []
                        elif not states_filtered[
                            states_filtered["country"] == st.session_state["country"]
                        ]["state"].empty:
                            state_dropdown = ["all"]
                            state_dropdown += states_filtered[
                                states_filtered["country"]
                                == st.session_state["country"]
                            ]["state"].to_list()

                    st.selectbox(
                        "State",
                        state_dropdown,
                        key="state",
                        format_func=lambda x: _format(x, "state"),
                    )

        self.weather_data_dropdown = self.weather_data_file_list[
            ["region", "country", "state", "title", "file_url", "lon", "lat"]
        ].to_dict("records")

        def _filter_check(filter_word):
            if filter_word in st.session_state:
                if st.session_state[filter_word] is not None:
                    if "all" not in st.session_state[filter_word]:
                        return True
            return False

        for filter_word in ["state", "country", "region"]:
            if _filter_check(filter_word):
                self.weather_data_dropdown = [
                    v
                    for v in self.weather_data_dropdown
                    if v[filter_word] == st.session_state[filter_word]
                ]
                break

        self.file_name = st.sidebar.selectbox(
            "Weather Data File List",
            self.weather_data_dropdown,
            key="weather_data_file",
            format_func=lambda x: _format(x, "weather_data"),
            help="A list of available weather data files (Keyword Search Enabled)",
        )

    # This method is callback. This method resets the settings when another radio option is selected.
    def _filter_settings_reset(self):
        if "filter_option" in st.session_state:
            if st.session_state.filter_option != self.sort_list:
                if "user_lat" in st.session_state:
                    st.session_state.user_lat = self.default_lat
                if "user_lng" in st.session_state:
                    st.session_state.user_lng = self.default_lon
            if st.session_state.filter_option != self.filter_list:
                if "region" in st.session_state:
                    st.session_state.region = "all"

    # def _get_advanced_search_dropdowns(self):
    #     regions = self.weather_data_file_list['region'].unique()
    #     regions_dropdown = [{
    #         "title": "All",
    #         "pf": 'all',
    #     }] * (len(regions) + 1)
    #     countries_dropdown = {"All": ['All']}
    #     states_dropdown = {"All": ['All']}
    #     for i in range(len(regions)):
    #         regions_str = regions[i].split('_')
    #         for j in range(len(regions_str)):
    #             if (regions_str[j] == 'wmo'):
    #                 regions_str[j] = regions_str[j].upper()
    #             elif (regions_str[j] != 'and'):
    #                 regions_str[j] = regions_str[j].capitalize()
    #             else:
    #                 regions_str[j] = regions_str[j]
    #         regions_dropdown_title = ' '.join(regions_str)
    #         regions_dropdown[int(regions_str[-1])] = {
    #             "title": regions_dropdown_title,
    #             "pf": regions[i]
    #         }

    #         countries_dropdown_individual_region = self.weather_data_file_list[self.weather_data_file_list['region'] == regions[i]]['country'].unique().tolist()
    #         countries_dropdown[regions[i]] = ['All in Region '+regions[i][-1]] + countries_dropdown_individual_region
    #         for j in range(len(countries_dropdown_individual_region)):
    #             states_dropdown_individual_country = self.weather_data_file_list[self.weather_data_file_list['country'] == countries_dropdown_individual_region[j]]['state'].unique().tolist()
    #             states_dropdown_individual_country = list(filter(None, states_dropdown_individual_country))
    #             states_dropdown[countries_dropdown_individual_region[j]] = ['All in '+countries_dropdown_individual_region[j]] + states_dropdown_individual_country

    #     weather_data_dropdown = self.weather_data_file_list[['region', 'country', 'state', 'title', 'file_url']].to_dict('records')
    #     return regions_dropdown, countries_dropdown, states_dropdown, weather_data_dropdown

    # # This method is callback. This method resets the settings when another radio option is selected.
    # def _filter_settings_reset(self):
    #     if 'filter_option' in st.session_state:
    #         if st.session_state.filter_option != self.sort_list:
    #             if 'user_lat' in st.session_state:
    #                 st.session_state.user_lat = self.default_lat
    #             if 'user_lng' in st.session_state:
    #                 st.session_state.user_lng = self.default_lon
    #         if st.session_state.filter_option != self.filter_list:
    #             if 'region' in st.session_state:
    #                 st.session_state.region = "all"
    #                 # st.session_state.region = {
    #                 #     "title": "All",
    #                 #     "pf": "all"
    #                 # }

    # def _check_if_a_valid_option_is_selected(self, var_to_check, str_to_check):
    #     if var_to_check in st.session_state:
    #         if st.session_state[var_to_check] is not None:
    #             if var_to_check == 'region':
    #                 if str_to_check not in st.session_state[var_to_check]['pf']:
    #                     return True
    #             else:
    #                 if str_to_check not in st.session_state[var_to_check]:
    #                     return True
    #     return False

    # # This method populates the advanced search panel and weather data file list
    # def advanced_search_bak(self):
    #     regions_dropdown, countries_dropdown, states_dropdown, weather_data_dropdown = self._get_advanced_search_dropdowns()
    #     expander = st.sidebar.expander(label='Weather Data Search')
    #     with expander:
    #         st.radio("Search", [self.sort_list, self.filter_list], key='filter_option', on_change=self._filter_settings_reset)

    #         if 'filter_option' in st.session_state:
    #             if st.session_state.filter_option == self.sort_list:
    #                 st.number_input("Latitude", -90.0, 90.0, 53.4, 0.1, key='user_lat')
    #                 st.number_input("Longitude", -180.0, 180.0, -1.5, 0.1, key='user_lng')

    #             if st.session_state.filter_option == self.filter_list:
    #                 st.selectbox(
    #                     "Region",
    #                     regions_dropdown,
    #                     format_func=lambda x: x['title'],
    #                     key='region'
    #                 )
    #                 epw_col1, epw_col2 = st.columns(2)

    #                 if 'region' in st.session_state:
    #                     if st.session_state.region['title'] == 'All':
    #                         countries_dropdown = []
    #                     else:
    #                         countries_dropdown = countries_dropdown[st.session_state.region['pf']]
    #                 epw_col1.selectbox("Country", countries_dropdown, key='country')

    #                 states_dropdown_options = []
    #                 if self._check_if_a_valid_option_is_selected('country', 'All in'):
    #                     if len(states_dropdown[st.session_state.country]) > 1:
    #                         states_dropdown_options = states_dropdown[st.session_state.country]

    #                 epw_col2.selectbox("State", states_dropdown_options, key='state')

    #                 if self._check_if_a_valid_option_is_selected('region', 'all'):
    #                     if self._check_if_a_valid_option_is_selected('country', 'All in'):
    #                         if self._check_if_a_valid_option_is_selected('state', 'All in'):
    #                             results = []
    #                             for item in weather_data_dropdown:
    #                                 if item['state'] is not None:
    #                                     if item['state'] in st.session_state.state:
    #                                         results.append(item)
    #                             weather_data_dropdown = results
    #                         else:
    #                             weather_data_dropdown = [ d for d in weather_data_dropdown if d['country'] in st.session_state.country]
    #                     else:
    #                         weather_data_dropdown = [ d for d in weather_data_dropdown if d['region'] in st.session_state.region['pf']]

    #     self.file_name = st.sidebar.selectbox(
    #         'Weather Data File List',
    #         weather_data_dropdown,
    #         format_func=lambda x: x['title'],
    #         help="A list of available weather data files (Keyword Search Enabled)"
    #     )

    # XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
    # EPW Filter
    # XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX

    # This method passes the time filter parameters to _df_filter_pipeline for filtering
    def df_filter(self, file_title):
        # Read the corresponding filter parameters from st.session_state according to feature (file_title)
        time_var = {
            "start_month": 1,
            "start_day": 1,
            "end_month": 12,
            "end_day": 31,
            "start_hour": 1,
            "end_hour": 24,
        }
        for var in time_var.keys():
            if file_title + "_" + var in st.session_state:
                if (var == "start_month") | (var == "end_month"):
                    time_var[var] = st.session_state[file_title + "_" + var]["value"]
                else:
                    time_var[var] = st.session_state[file_title + "_" + var]

        # filter by day and month
        direction = (time_var["end_month"] > time_var["start_month"]) | (
            (time_var["end_month"] == time_var["start_month"])
            & (time_var["end_day"] >= time_var["start_day"])
        )
        range = (
            (
                (self.dataframe["Month"] > time_var["start_month"])
                | (
                    (self.dataframe["Month"] == time_var["start_month"])
                    & (self.dataframe["Day"] >= time_var["start_day"])
                )
            ),
            (
                (self.dataframe["Month"] < time_var["end_month"])
                | (self.dataframe["Month"] == time_var["end_month"])
                & (self.dataframe["Day"] <= time_var["end_day"])
            ),
        )
        self._df_filter_pipeline(direction, range)

        # filter by hour
        direction = time_var["end_hour"] >= time_var["start_hour"]
        range = (
            (self.dataframe["Hour"] >= time_var["start_hour"]),
            (self.dataframe["Hour"] <= time_var["end_hour"]),
        )
        self._df_filter_pipeline(direction, range)

    # This method filters the data
    def _df_filter_pipeline(self, start_month_before_end_month, range):
        #
        # Operator AND is used (start_month_before_end_month = True) if in dropdowns start month is before end month e.g. start: Feb, end: Nov
        # e.g. May is valid out because it is after Feb **AND** before Nov
        #
        # Operator OR is used (start_month_before_end_month = False) if start month is after end month e.g. start: Nov, end: Feb, as it
        # indicates the desired range is Jan to Feb and Nov to Dec
        # e.g. Jan is valid because it is after Nov **OR** before Feb
        #
        filter_operator = (
            operator.__and__ if start_month_before_end_month else operator.__or__
        )
        self.dataframe = self.dataframe.loc[filter_operator(range[0], range[1])]

    def _select_weather_data_from_map(self):
        map_event = st.session_state.get("weather_map")
        if not map_event:
            return

        try:
            selected_stations = map_event["selection"]["objects"]["weather-stations"]
            selected_url = selected_stations[0].get("file_url")
        except (AttributeError, IndexError, KeyError, TypeError):
            return

        if not selected_url:
            return

        selected_weather_data = next(
            (
                weather_data
                for weather_data in self.weather_data_dropdown
                if weather_data.get("file_url") == selected_url
            ),
            None,
        )
        if selected_weather_data is not None:
            st.session_state["weather_data_file"] = selected_weather_data

    def map_viewer(self):
        st.sidebar.markdown(WEATHER_MAP_CSS, unsafe_allow_html=True)
        layer = pdk.Layer(
            "ScatterplotLayer",
            self.weather_data_dropdown,
            id="weather-stations",
            pickable=True,
            auto_highlight=False,
            opacity=1.0,
            filled=True,
            stroked=True,
            radius_scale=2,
            radius_min_pixels=10,
            radius_max_pixels=4,
            line_width_min_pixels=0.01,
            get_position="[lon, lat]",
            get_fill_color=[220, 20, 20, 255],
            get_line_color=[120, 0, 0, 255],
        )

        selected = pd.DataFrame(self.file_name, index=[0])
        layer2 = pdk.Layer(
            "ScatterplotLayer",
            selected,
            id="selected-weather-station",
            pickable=False,
            opacity=1.0,
            filled=True,
            stroked=True,
            radius_scale=2,
            radius_min_pixels=10,
            radius_max_pixels=7,
            line_width_min_pixels=0.01,
            get_position="[lon, lat]",
            get_fill_color=[0, 82, 255, 255],
            get_line_color=[0, 35, 130, 255],
        )

        view_state = pdk.ViewState(
            latitude=selected["lat"].iloc[0],
            longitude=selected["lon"].iloc[0],
            zoom=4,
            min_zoom=1,
            max_zoom=30,
            height=170,
        )

        r = pdk.Deck(
            layers=[layer, layer2],
            initial_view_state=view_state,
            tooltip={
                "html": "<b>Title: </b> {title} <br />"
                "<b>Latitude: </b> {lat} <br /> "
                "<b>Longitude: </b> {lon} <br /> "
            },
            **_weather_basemap_kwargs(),
        )

        # Streamlit fades unselected objects after a pydeck selection. Changing
        # the widget identity with the selected station consumes the click and
        # clears that transient visual selection on the following rerun.
        map_widget_key = f"weather_map:{self.file_name['file_url']}"

        def select_weather_data():
            st.session_state["weather_map"] = st.session_state.get(map_widget_key)
            self._select_weather_data_from_map()

        st.sidebar.pydeck_chart(
            r,
            height=500,
            key=map_widget_key,
            on_select=select_weather_data,
            selection_mode="single-object",
        )
        st.sidebar.caption("🔴 Available weather data   🔵 Selected weather data")
