'''
This class is the framework of the web-app. 
It is called and run (instantiated) in app.py.
'''

# import datetime
import streamlit as st
from apps.helpers.epw_helper import EPWError, EPWHelper
from apps.helpers.ui_helper import UIHelper
from apps.helpers.perf import finish_rerun, start_rerun
from apps.helpers.station_picker import station_summary


class MultiApp:
    def __init__(self):
        self.apps = []

    # This method allows you to add features (script files) to the 'Select Feature' dropdown menu on the sidebar
    def add_app(self, title, file_title, func):
        self.apps.append({
            "title": title,
            "file_title": file_title,
            "function": func
        })

    # This method starts the web-app
    def run(self):
        start_rerun()
        st.sidebar.write('# PyClim')

        ui = UIHelper()

        # Navigation is intentionally first: About and menu changes never load a
        # catalog, map, or weather dataset.
        app = st.sidebar.selectbox(
            'Page:',
            self.apps,
            format_func=lambda item: (
                'Home / About' if item['file_title'] == 'intro' else item['title']
            ),
        )
        app_info = {'title': app['title'], 'file_title': app['file_title']}
        if app['file_title'] == 'intro':
            st.sidebar.caption(
                'Choose an analysis page above to select a weather station and create charts.'
            )
            app['function'](app_info, None, ui)
            finish_rerun(feature=app['file_title'])
            return

        epw = EPWHelper()
        # Ordinary chart reruns send only this compact committed-station summary.
        # The catalog and map exist solely inside the on-demand picker dialog.
        station = station_summary()
        epw.file_name = {
            "station_id": station.station_id, "title": station.title,
            "file_url": station.epw_url, "zip_url": station.zip_url,
            "region": station.region, "country": station.country,
            "state": station.state, "lon": station.longitude,
            "lat": station.latitude,
        }

        if 'epw_valid' not in st.session_state:
            st.session_state['epw_valid'] = True

        # begin_time = datetime.datetime.now()

        try:
            # Fetch the epw dataframe and header info
            epw.read_epw_f(epw.file_name['file_url'])
        except (EPWError, FileNotFoundError):
            st.session_state['epw_valid'] = False
            st.error('Unable to read the selected epw file. Please select a different one.')
        else:
            st.session_state['epw_valid'] = False if epw.dataframe.empty else True

        # st.write(datetime.datetime.now() - begin_time)

        if st.session_state['epw_valid']:
            st.sidebar.markdown(
                "Latitude: " + str(epw.lat) +
                " Longitude: " + str(epw.lng) +
                "<br>Time Zone: " + str(epw.timezone),
                unsafe_allow_html=True
            )
            st.sidebar.write("---")

            # Filter dataset if applicable
            if (app['file_title'] == 'windrose') or (app['file_title'] == 'psychros'):
                epw.df_filter(app['file_title'])

            st.sidebar.write("---")

            # Run the selected feature script
            app['function'](app_info, epw, ui)

            with st.sidebar:
                st.write("---")
                st.link_button("View Visitor Stats", "https://statcounter.com/p12570505/?guest=1")
        finish_rerun(feature=app['file_title'])
