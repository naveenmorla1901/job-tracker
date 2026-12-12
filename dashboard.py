"""
Enhanced dashboard for the Job Tracker application with dynamic filters and role visualization
"""
import streamlit as st
import sys
import os
import logging
import argparse
import pathlib

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('job_tracker.dashboard')

# Add app directory to path
sys.path.append(os.path.abspath(os.path.dirname(__file__)))

# Import dashboard components
from dashboard_components.jobs_page import display_jobs_page
from dashboard_components.ai_jobs_page import display_ai_jobs_page
from dashboard_components.latest_jobs_page import display_latest_jobs_page
from dashboard_components.matches_page import display_matches_page
from app.dashboard.logs import display_logs_page
from app.dashboard.auth import login_page, user_settings_page, user_menu, is_authenticated, is_admin, auth_required, admin_required, check_for_auth_cookie
from app.dashboard.user_jobs import tracked_jobs_page
from app.dashboard.admin import admin_users_page
# Analytics page removed as requested

GA_TRACKING_ID = "G-EGVJQG5M34"

GA_SNIPPET = f"""<!-- Google tag (gtag.js) -->
<script async src="https://www.googletagmanager.com/gtag/js?id={GA_TRACKING_ID}"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){{dataLayer.push(arguments);}}
  gtag('js', new Date());
  gtag('config', '{GA_TRACKING_ID}');
</script>"""


def _inject_ga_into_streamlit_index():
    """Patch Streamlit's index.html to include Google Analytics in the <head>.

    Streamlit's st.markdown strips <script> tags and st.components.v1.html
    renders inside an iframe, so neither can place the GA tag in the main
    document.  The only reliable approach is to modify the served index.html
    directly.  The patch is idempotent — it checks for the tracking ID before
    writing.
    """
    index_path = pathlib.Path(st.__file__).parent / "static" / "index.html"
    try:
        html = index_path.read_text(encoding="utf-8")
        if GA_TRACKING_ID in html:
            return  # already patched
        html = html.replace("<head>", f"<head>\n{GA_SNIPPET}", 1)
        index_path.write_text(html, encoding="utf-8")
        logger.info("Google Analytics tag injected into Streamlit index.html")
    except Exception as e:
        logger.warning(f"Could not patch Streamlit index.html for GA: {e}")


_inject_ga_into_streamlit_index()


def parse_arguments():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(description='Job Tracker Dashboard')
    parser.add_argument('--api-url', dest='api_url', 
                        help='API URL (e.g., https://api.example.com/api)')
    return parser.parse_args()

def main():
    """Main dashboard application entry point"""
    # Parse command line arguments
    args = parse_arguments()
    
    # Set API URL from command line argument if provided
    if args.api_url:
        os.environ['JOB_TRACKER_API_URL'] = args.api_url
        logger.info(f"Using API URL from command line: {args.api_url}")
    else:
        # Force API URL to port 8001 if not explicitly set
        os.environ['JOB_TRACKER_API_URL'] = 'http://localhost:8001/api'
        logger.info(f"Setting default API URL to: http://localhost:8001/api")
    
    # Setup page configuration - MUST be the first Streamlit command
    st.set_page_config(
        page_title="Job Tracker Dashboard",
        page_icon="💼",
        layout="wide",
        initial_sidebar_state="expanded"
    )
    
    # Check for saved authentication cookie before rendering the rest of the page
    if not is_authenticated():
        # Try to restore session from cookie
        check_for_auth_cookie()
    
    # Load custom CSS
    with open(os.path.join(os.path.dirname(__file__), "static", "custom.css")) as f:
        st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)
        
    # Load compact CSS for more compact tables and UI elements
    compact_css_path = os.path.join(os.path.dirname(__file__), "static", "css", "compact.css")
    if os.path.exists(compact_css_path):
        with open(compact_css_path) as f:
            st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)
    
    # Load custom JavaScript for more compact job listings
    with open(os.path.join(os.path.dirname(__file__), "static", "compact_jobs.js")) as f:
        st.markdown(f"<script>{f.read()}</script>", unsafe_allow_html=True)
        
    # Load simplified analytics helper functions
    with open(os.path.join(os.path.dirname(__file__), "static", "analytics.js")) as f:
        st.markdown(f"<script>{f.read()}</script>", unsafe_allow_html=True)
        
    # GA tag is injected into Streamlit's index.html at module load time
    # (see _inject_ga_into_streamlit_index above)
    
    # API URL is configured behind the scenes
    from dashboard_components.utils import get_api_url
    current_api_url = get_api_url()
    
    # Initialize session state for page navigation if not exists
    if 'page' not in st.session_state:
        st.session_state.page = 'latest'
    
    # Display user auth menu in sidebar
    user_menu()
    
    # Add page navigation to sidebar
    st.sidebar.title("Navigation")
    
    # Different navigation options based on auth status
    if is_authenticated():
        # Newest first: catching postings early matters more than the score.
        pages = ["Newest DS/ML/AI", "Best Matches", "AI & DS Jobs", "Jobs Dashboard"]
        
        # Add admin pages if user is admin
        if is_admin():
            pages.extend(["User Management", "System Logs"])
            
        page = st.sidebar.radio("Go to", pages)
        
        # Map selected page to session state
        if page == "Newest DS/ML/AI":
            st.session_state.page = 'latest'
        elif page == "Best Matches":
            st.session_state.page = 'matches'
        elif page == "Jobs Dashboard":
            st.session_state.page = 'jobs'
        elif page == "AI & DS Jobs":
            st.session_state.page = 'ai_jobs'
        elif page == "User Management" and is_admin():
            st.session_state.page = 'admin_users'
        elif page == "System Logs" and is_admin():
            st.session_state.page = 'system_logs'
        # Analytics page removed as requested
    else:
        # Not authenticated, simplified menu
        pages = ["Newest DS/ML/AI", "Best Matches", "AI & DS Jobs", "Jobs Dashboard", "Login"]
        page = st.sidebar.radio("Go to", pages)

        if page == "Newest DS/ML/AI":
            st.session_state.page = 'latest'
        elif page == "Best Matches":
            st.session_state.page = 'matches'
        elif page == "Jobs Dashboard":
            st.session_state.page = 'jobs'
        elif page == "AI & DS Jobs":
            st.session_state.page = 'ai_jobs'
        elif page == "Login":
            st.session_state.page = 'login'
    
    # Display the selected page based on session state
    current_page = st.session_state.page
    
    if current_page == 'latest':
        display_latest_jobs_page()
    elif current_page == 'matches':
        display_matches_page()
    elif current_page == 'jobs':
        display_jobs_page()
    elif current_page == 'ai_jobs':
        display_ai_jobs_page()
    elif current_page == 'tracked_jobs':
        tracked_jobs_page()
    elif current_page == 'admin_users':
        # Check if user is admin for protected pages
        if is_admin():
            admin_users_page()
        else:
            st.error("You don't have permission to view this page")
            st.session_state.page = 'jobs'
            st.rerun()
    elif current_page == 'system_logs':
        # Check if user is admin for protected pages
        if is_admin():
            display_logs_page()
        else:
            st.error("You don't have permission to view this page")
            st.session_state.page = 'jobs'
            st.rerun()
    # Analytics page removed as requested
    elif current_page == 'login':
        login_page()
    elif current_page == 'settings':
        user_settings_page()
    else:
        display_jobs_page()

if __name__ == "__main__":
    main()
