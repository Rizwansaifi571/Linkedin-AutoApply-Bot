'''
Author:     Mohd Rizwan
LinkedIn:   https://www.linkedin.com/in/rizwansaifi2614/

Copyright (c) 2026 Mohd Rizwan

License:    MIT License
            https://opensource.org/license/mit
            
GitHub:     https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

version:    26.01.20.5.08
'''


###################################################### CONFIGURE YOUR BOT HERE ######################################################

# >>>>>>>>>>> LinkedIn Settings <<<<<<<<<<<

# Keep the External Application tabs open?
close_tabs = False                  # True or False, Note: True or False are case-sensitive
'''
Note: RECOMMENDED TO LEAVE IT AS `True`, if you set it `False`, be sure to CLOSE ALL TABS BEFORE CLOSING THE BROWSER!!!
'''

# Follow easy applied companies
follow_companies = False            # True or False, Note: True or False are case-sensitive

# After applying, contact the people under "Meet the hiring team" of that job: a connection
# request, or a direct message to someone who is already a 1st-degree connection.
connect_hr = False                  # True or False, Note: True or False are case-sensitive

# The note sent with a connection request, max 200 characters after filling in. You can use
# {first_name}, {job_title}, {company}, {job_link} and {my_name}. Leave it empty to never send a note.
connect_request_message = "Hi {first_name}, I applied for the {job_title} role at {company} and would love to connect: {job_link} Thanks, {my_name}"

# LinkedIn allows only a few personalised invitations a month without Premium. When they are
# used up: True = still send the request, without a note. False = don't send it.
connect_without_note = True         # True or False, Note: True or False are case-sensitive

# The direct message sent when the person is already a connection. Same placeholders, no
# length limit. Leave it empty to never message anyone.
hr_direct_message = "Hi {first_name}, hope you're doing well! I just applied for the {job_title} role at {company} ({job_link}) and saw that you're part of the hiring team. I'm very interested in this position and would be glad to share more about my experience or answer any questions. Would you be open to a quick chat? Thank you, {my_name}"

# The other text offered when you message a connection from the People tab: asking for a referral. Same placeholders.
hr_referral_message = "Hi {first_name}, hope you're doing well! I applied for the {job_title} role at {company}: {job_link} I'm very interested in this position. Would you be open to referring me, or pointing me to the right person? I'm happy to send my resume and any details you need. Thank you, {my_name}"

# Follow-up to someone you already messaged, sent from the People tab of the applied jobs page. Same placeholders.
hr_follow_up_message = "Hi {first_name}, I wanted to follow up on my application for the {job_title} role at {company}: {job_link} I'm still very interested and would be happy to share anything that helps with your decision. Is there any update on the next steps? Thank you for your time, {my_name}"

# Most connection requests to send per day. LinkedIn restricts accounts that send too many.
max_connect_requests_per_day = 10   # Only Non Negative Integers Eg: 0,1,2,3,....

# Do you want the program to run continuously until you stop it? (Beta)
run_non_stop = False                # True or False, Note: True or False are case-sensitive
'''
Note: Will be treated as False if `run_in_background = True`
'''
# The run also stops by itself after one full round of all searches without a new application.

# Stop the run after this many Easy Apply applications. 0 = no limit.
max_applications_per_run = 35       # Only Non Negative Integers Eg: 0,1,2,3,....
alternate_sortby = True             # True or False, Note: True or False are case-sensitive
cycle_date_posted = True            # True or False, Note: True or False are case-sensitive
stop_date_cycle_at_24hr = True      # True or False, Note: True or False are case-sensitive





# >>>>>>>>>>> RESUME GENERATOR (Experimental & In Development) <<<<<<<<<<<

# Give the path to the folder where all the generated resumes are to be stored
generated_resume_path = "all resumes/" # (In Development)





# >>>>>>>>>>> Global Settings <<<<<<<<<<<

# Directory and name of the files where history of applied jobs is saved (Sentence after the last "/" will be considered as the file name).
file_name = "all excels/all_applied_applications_history.csv"
failed_file_name = "all excels/all_failed_applications_history.csv"
logs_folder_path = "logs/"

# How much detail to write to logs/log.txt and print while the tool runs.
# "DEBUG" for everything, "INFO" for the normal running commentary, "WARNING" for only
# what went wrong, "ERROR" for only crashes. Anything unrecognised falls back to "INFO".
log_level = "INFO"                  # "DEBUG", "INFO", "WARNING" or "ERROR" (case-insensitive)

# Set the maximum amount of time allowed to wait between each click in secs
click_gap = 1                       # Enter max allowed secs to wait approximately. (Only Non Negative Integers Eg: 0,1,2,3,....)

# If you want to see Chrome running then set run_in_background as False (May reduce performance). 
run_in_background = False           # True or False, Note: True or False are case-sensitive ,   If True, this will make pause_at_failed_question, pause_before_submit and run_in_background as False

# If you want to disable extensions then set disable_extensions as True (Better for performance)
disable_extensions = False          # True or False, Note: True or False are case-sensitive

# Dry run: fill in every application and stop at the Review step WITHOUT submitting.
# Useful for testing the bot, or for checking what it would answer before trusting it.
stop_before_submit = False          # True or False, Note: True or False are case-sensitive

# Run in safe mode. Set this true if chrome is taking too long to open or if you have multiple profiles in browser. This will open chrome in guest profile!
safe_mode = True                    # True or False, Note: True or False are case-sensitive

# Do you want scrolling to be smooth or instantaneous? (Can reduce performance if True)
smooth_scroll = False               # True or False, Note: True or False are case-sensitive

# If enabled (True), the program would keep your screen active and prevent PC from sleeping. Instead you could disable this feature (set it to false) and adjust your PC sleep settings to Never Sleep or a preferred time. 
keep_screen_awake = True            # True or False, Note: True or False are case-sensitive (Note: Will temporarily deactivate when any application dialog boxes are present (Eg: Pause before submit, Help needed for a question..))

# Automatically download and manage the matching Chrome driver, so you don't have to install ChromeDriver yourself. If False, you must install a matching ChromeDriver manually (see setup step 5).
auto_manage_driver = True          # True or False, Note: True or False are case-sensitive

# Do you want to get alerts on errors related to AI API connection?
showAiErrorAlerts = False            # True or False, Note: True or False are case-sensitive











############################################################################################################
'''
THANK YOU for using my tool 😊! Wishing you the best in your job hunt 🙌🏻!

Sharing is caring! If you found this tool helpful, please share it with your peers 🥺. Your support keeps this project alive.

As an independent developer, I pour my heart and soul into creating tools like this, driven by the genuine desire to make a positive impact.

Your support, whether through donations big or small or simply spreading the word, means the world to me and helps keep this project alive and thriving.

Gratefully yours 🙏🏻,
Mohd Rizwan
'''

# --- Load user settings saved by the local control panel (user_config.json).
# --- No-op if that file is absent: values fall back to the defaults above.
from config import _overrides as _o
_o.apply(__name__, globals())
############################################################################################################