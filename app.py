import os
import json 
from datetime import datetime, timedelta
from flask import Flask, request, redirect, session, url_for, jsonify
from flask_cors import CORS
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# --- Configuration ---
CLIENT_SECRETS_FILE = 'credentials.json'
SCOPES = ['https://www.googleapis.com/auth/calendar.events']
API_SERVICE_NAME = 'calendar'
API_VERSION = 'v3'

app = Flask(__name__)
app.secret_key = 'your_super_secret_key_here' # Change this!

# --- FIX: Update CORS to allow both localhost and 127.0.0.1 ---
CORS(app, supports_credentials=True, resources={
    r"/*": {
        "origins": ["http://localhost:5500", "http://127.0.0.1:5500"]  # CHANGED
    }
})

def get_google_credentials():
    """Gets stored Google credentials from the session."""
    credentials = None
    if 'credentials' in session:
        creds_info = json.loads(session['credentials'])
        credentials = Credentials.from_authorized_user_info(creds_info, SCOPES)
    
    if credentials and credentials.expired and credentials.refresh_token:
        try:
            credentials.refresh(Request())
            session['credentials'] = credentials.to_json()
        except Exception as e:
            print(f"Error refreshing token: {e}")
            return None 
    return credentials

@app.route('/authorize')
def authorize():
    """Starts the OAuth 2.0 authorization flow."""
    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        redirect_uri=url_for('oauth2callback', _external=True)
    )
    authorization_url, state = flow.authorization_url(
        access_type='offline',
        prompt='consent'
    )
    session['state'] = state
    return redirect(authorization_url)

@app.route('/oauth2callback')
def oauth2callback():
    """Callback endpoint for Google's OAuth flow."""
    state = session.get('state')
    
    if not state or state != request.args.get('state'):
        print(f"State mismatch. Session state: {state}, Request state: {request.args.get('state')}")
        return 'Invalid state. Please clear your cookies and try again.', 400

    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        state=state,
        redirect_uri=url_for('oauth2callback', _external=True)
    )
    
    authorization_response = request.url
    flow.fetch_token(authorization_response=authorization_response)
    
    session['credentials'] = flow.credentials.to_json()
    
    return redirect('http://localhost:5500/main.html')

@app.route('/create-reminder', methods=['POST'])
def create_reminder():
    """API endpoint to create a Google Calendar event."""
    credentials = get_google_credentials()
    
    if not credentials or not credentials.valid:
        return jsonify({
            "status": "error", 
            "message": "User not authenticated or token expired.",
            "action": "authorize"
        }), 401

    try:
        service = build(API_SERVICE_NAME, API_VERSION, credentials=credentials)
        data = request.json
        
        medicine_name = data.get('medicine')
        from_date = data.get('fromDate')
        to_date = data.get('toDate')
        times = data.get('times', []) 

        if not all([medicine_name, from_date, to_date, times]):
            return jsonify({"status": "error", "message": "Missing data"}), 400

        until_date = datetime.strptime(to_date, '%Y-%m-%d')
        until_date = until_date.replace(hour=23, minute=59, second=59)
        until_rrule = until_date.strftime('%Y%m%dT%H%M%SZ')

        created_events = []
        
        for time_str in times:
            start_dt = datetime.strptime(f"{from_date} {time_str}", '%Y-%m-%d %H:%M')
            end_dt = start_dt + timedelta(minutes=30)
            
            start_iso = start_dt.isoformat()
            end_iso = end_dt.isoformat()
            
            user_timezone = 'Asia/Kolkata' # TODO: This should be dynamic

            event_body = {
                'summary': f"Take {medicine_name}",
                'description': f"Reminder to take {medicine_name}.",
                'start': {
                    'dateTime': start_iso,
                    'timeZone': user_timezone,
                },
                'end': {
                    'dateTime': end_iso,
                    'timeZone': user_timezone,
                },
                'recurrence': [
                    f'RRULE:FREQ=DAILY;UNTIL={until_rrule}'
                ],
                'reminders': {
                    'useDefault': False,
                    'overrides': [
                        {'method': 'popup', 'minutes': 10}, 
                        {'method': 'email', 'minutes': 15},
                    ],
                },
            }

            created_event = service.events().insert(
                calendarId='primary', 
                body=event_body
            ).execute()
            created_events.append(created_event.get('htmlLink'))

        return jsonify({
            "status": "success", 
            "message": f"Created {len(created_events)} recurring events.",
            "links": created_events
        }), 201

    except HttpError as error:
        print(f'An error occurred: {error}')
        return jsonify({"status": "error", "message": str(error)}), 500
    except Exception as e:
        print(f'An unexpected error occurred: {e}')
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/logout')
def logout():
    """Clears the server-side session."""
    session.pop('credentials', None)
    session.pop('state', None)
    return 'Logged out from server', 200

if __name__ == '__main__':
    os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'
    app.run(port=5000, debug=True)