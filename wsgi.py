import os
import sys
'''hi i'm yahia saad and i created this file specialy for PythonAnywhere wsgi'''
project_home = "/home/SliveBe/mysite"
if project_home not in sys.path:
    sys.path.insert(0, project_home)
os.environ["DEVICE_API_KEY"] = "jWySlCCR4aqDAd-39X1mpUqdLw4n1k1JdnrvwUMZ388"

os.environ["DASHBOARD_API_KEY"] = "uyN5I6tr4zOPLjPbPxQyFDOKVEiZfsPE_4ImvqUsk8w"
os.environ["DATABASE_PATH"] = "/home/SliveBe/mysite/instance/devices.sqlite3"
os.environ["CORS_ORIGINS"] = "http://127.0.0.1:8080"

from app import app as application
