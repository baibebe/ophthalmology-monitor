from scraper.browser import collect_phones


collect_phones(
    input_file="data/clean_clinics.json",
    output_file="data/clinics_details.json"
)