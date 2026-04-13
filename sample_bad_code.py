"""
Sample Python file with intentional issues — use this to test the reviewer.
"""

import os
import pickle
import subprocess

# BAD: hardcoded credentials
DB_PASSWORD = "super_secret_123"
API_KEY = "sk-prod-abcdef1234567890"

def get_user(user_id):
    # BAD: SQL injection vulnerability
    query = "SELECT * FROM users WHERE id = " + user_id
    return query

def load_data(filename):
    # BAD: unsafe pickle deserialization
    with open(filename, "rb") as f:
        return pickle.load(f)

def run_command(user_input):
    # BAD: shell injection
    result = subprocess.run(f"ls {user_input}", shell=True, capture_output=True)
    return result.stdout

def calculate_sum(numbers):
    # BAD: no type hints, no error handling, inefficient
    total = 0
    for i in range(len(numbers)):
        total = total + numbers[i]
    return total

class DataProcessor:
    def __init__(self):
        self.data = []
        self.results = []
        self.errors = []
        self.processed = False
        self.cache = {}
        self.db = None

    def process(self, x):
        # BAD: broad exception catch, no logging
        try:
            result = x * 2
            self.results.append(result)
        except:
            pass

    def get_results(self):
        # BAD: returns mutable internal list
        return self.results

    def connect(self, host, port, user, password):
        # BAD: password in plain text parameter
        connection_str = f"postgresql://{user}:{password}@{host}:{port}/db"
        self.db = connection_str

def fetch_url(url):
    # BAD: no timeout, no error handling
    import urllib.request
    return urllib.request.urlopen(url).read()

# BAD: global mutable state
GLOBAL_CACHE = {}

def cached_compute(key, value):
    if key not in GLOBAL_CACHE:
        GLOBAL_CACHE[key] = value * 100
    return GLOBAL_CACHE[key]
