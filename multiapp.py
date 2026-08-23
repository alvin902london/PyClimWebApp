'''
This class is the framework of the web-app. 
It is called and run (instantiated) in app.py.
'''

from importlib import import_module

import streamlit as st

from apps.helpers.epw_helper import EPWError, EPWHelper
from apps.helpers.perf import finish_rerun, start_rerun
from apps.helpers.station_picker import render_sidebar_station_picker
from apps.helpers.ui_helper import UIHelper

VISITOR_STATS_HTML = """
<div style="text-align: center">
  <a href="https://statcounter.com/p12570505/?guest=1" target="_blank">
    View Visitor Stats
  </a><br>
  <a href="https://statcounter.com/p12570505/?guest=1" target="_blank">
    <img src="https://c.statcounter.com/12570505/0/a197d8ba/0/"
         alt="PyClim visitor count">
  </a>
</div>
"""


class MultiApp:
    def __init__(self):
        self.apps = []

    # This method allows you to add features (script files) to the 'Select Feature' dropdown menu on the sidebar
    def add_app(self, title, file_title, module_path):
        self.apps.append({
            "title": title,
            "file_title": file_title,
            "module_path": module_path,
        })

    # This method starts the web-app
    def run(self):
        start_rerun()
        st.sidebar.write('# PyClim')

        ui = UIHelper()

        # Station controls are permanent and precede navigation on every page.
        station = render_sidebar_station_picker()
        location_slot = st.sidebar.container()
        location_divider_slot = st.sidebar.container()

        app = st.sidebar.selectbox(
            'Analysis Tools:',
            self.apps,
            format_func=lambda item: item['title'],
        )
        app_info = {'title': app['title'], 'file_title': app['file_title']}

        epw = EPWHelper()
        epw.file_name = {
            "station_id": station.station_id, "title": station.title,
            "file_url": station.epw_url, "zip_url": station.zip_url,
            "region": station.region, "country": station.country,
            "state": station.state, "lon": station.longitude,
            "lat": station.latitude,
        }

        if 'epw_valid' not in st.session_state:
            st.session_state['epw_valid'] = True

        try:
            # Fetch the epw dataframe and header info
            epw.read_epw_f(epw.file_name['file_url'])
        except (EPWError, FileNotFoundError):
            st.session_state['epw_valid'] = False
            st.error('Unable to read the selected epw file. Please select a different one.')
            location_slot.markdown(
                "Latitude: " + str(station.latitude) +
                " Longitude: " + str(station.longitude) +
                "<br>Time Zone: unavailable",
                unsafe_allow_html=True
            )
            location_divider_slot.write("---")
        else:
            st.session_state['epw_valid'] = (
                epw.dataset is not None or not epw.dataframe.empty
            )

        if st.session_state['epw_valid']:
            location_slot.markdown(
                "Latitude: " + str(epw.lat) +
                " Longitude: " + str(epw.lng) +
                "<br>Time Zone: " + str(epw.timezone),
                unsafe_allow_html=True
            )
            location_divider_slot.write("---")

            # Filter dataset if applicable
            if (app['file_title'] == 'windrose') or (app['file_title'] == 'psychros'):
                epw.df_filter(app['file_title'])

            st.sidebar.write("---")

            # Run the selected feature script
            import_module(app['module_path']).app(app_info, epw, ui)
        elif app['file_title'] == 'intro':
            import_module(app['module_path']).app(app_info, epw, ui)

        with st.sidebar:
            if app['file_title'] != 'intro':
                st.write("---")
            st.markdown(VISITOR_STATS_HTML, unsafe_allow_html=True)
        finish_rerun(feature=app['file_title'])
