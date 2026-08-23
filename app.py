from multiapp import MultiApp

app = MultiApp()

# Page modules are imported only after their navigation option is selected.
app.add_app("About", "intro", "apps.intro")
app.add_app("Sun Path and Shading Analysis", "sunpath", "apps.sunpath")
app.add_app("Solar Geometry Subplots", "SolarGeo_subplots_solartime", "apps.SolarGeo_subplots_solartime")
app.add_app("Annual Solar Irradiation Surface Plot", "SolarIrradiation_Aniso", "apps.SolarIrradiation_Aniso")
app.add_app("Weather Analysis", "WeatherAnalysis", "apps.WeatherAnalysis")
app.add_app("Psychrometric Analysis", "psychros", "apps.psychros")
app.add_app("Wind Rose", "windrose", "apps.WindRose")


app.run()
