import os
import json
import time
import requests
import re
from utils import save_json, load_json, download_with_retry, parallel_download
from tqdm import tqdm

class PackageDownloader:
    def __init__(self, output_dir, concurrency=10):
        self.output_dir = output_dir
        self.metadata_dir = os.path.join(output_dir, "metadata")
        self.index_dir = os.path.join(output_dir, "indexes")
        self.concurrency = concurrency
        
        # Ensure directories exist
        os.makedirs(self.metadata_dir, exist_ok=True)
        os.makedirs(self.index_dir, exist_ok=True)
    
    def download_packages(self, package_names, resume=False):
        """Download metadata for specific package names"""
        print(f"Downloading {len(package_names)} PyPI packages...")
        
        # Check for existing packages if resuming
        if resume:
            existing = set(f.split('.')[0] for f in os.listdir(self.metadata_dir) if f.endswith('.json'))
            package_names = [pkg for pkg in package_names if pkg not in existing]
            print(f"Resuming download: {len(package_names)} packages remaining")
        
        # Prepare URL list
        urls = [f"https://pypi.org/pypi/{pkg}/json" for pkg in package_names]
        
        # Process function for parallel download
        def process_package(url, data):
            pkg_name = url.split('/')[-2]
            filepath = os.path.join(self.metadata_dir, f"{pkg_name}.json")
            save_json(data, filepath)
            return pkg_name
        
        # Download in parallel
        successful, failed = parallel_download(urls, process_package, max_workers=self.concurrency)
        
        print(f"Downloaded {len(successful)} PyPI packages successfully")
        if failed:
            print(f"Failed to download {len(failed)} packages")
            failed_pkgs = [url.split('/')[-2] for url in failed]
            save_json({"failed_packages": failed_pkgs}, os.path.join(self.index_dir, "failed_downloads.json"))
    
    def download_bulk(self, limit=1000, resume=False, sort_by=None):
        """Download bulk packages from PyPI
        
        Args:
            limit (int): Maximum number of packages to download
            resume (bool): Whether to resume a previous download
            sort_by (str, optional): How to sort packages ('popularity', None)
        """
        index_file = os.path.join(self.index_dir, "pypi_packages_index.json")
        popular_index_file = os.path.join(self.index_dir, "pypi_popular_packages_index.json")
        
        # Get or load package list
        package_names = []
        
        # Handle popularity sorting separately
        if sort_by == 'popularity':
            if os.path.exists(popular_index_file) and os.path.getsize(popular_index_file) > 0:
                print("Loading popular packages list from cached index...")
                index_data = load_json(popular_index_file)
                if index_data:
                    package_names = index_data
            else:
                print("Downloading PyPI popular packages list...")
                
                # Try various methods to get popular packages
                
                # Method 1: Use a curated list of top PyPI packages
                top_pypi_packages = [
                    "numpy", "pandas", "matplotlib", "requests", "django", "flask", 
                    "tensorflow", "torch", "scikit-learn", "scipy", "pytest", "sqlalchemy",
                    "beautifulsoup4", "pillow", "jupyter", "opencv-python", "fastapi",
                    "transformers", "nltk", "dash", "streamlit", "plotly", "seaborn",
                    "rich", "tqdm", "black", "celery", "pyyaml", "pytest", "flake8",
                    "mypy", "pydantic", "pendulum", "arrow", "scrapy", "httpx",
                    "uvicorn", "fastapi", "dask", "xgboost", "pyspark", "ray",
                    "boto3", "wagtail", "cryptography", "aiohttp", "gunicorn",
                    "redis", "pyjwt", "spacy", "pymongo", "psycopg2", "openpyxl",
                    "simplejson", "pyyaml", "ujson", "python-dotenv", "typer",
                    "click", "colorama", "jinja2", "setuptools", "pip", "wheel",
                    "sphinx", "sphinx-rtd-theme", "mkdocs", "twine", "virtualenv",
                    "poetry", "pipenv", "cookiecutter", "faker", "pytz", "dateutil",
                    "pyarrow", "watchdog", "pytest-cov", "pytest-xdist",
                    "tox", "coverage", "pre-commit", "isort", "pylint", "pycodestyle",
                    "pyparsing", "packaging", "attrs", "pygments",
                    "toml", "yapf", "pyflakes", "autopep8", "ansible",
                    "paramiko", "fabric", "sanic"
                ]
                
                # Method 2: Try to get data from PyPI downloads
                try:
                    # Try to get top packages by download count from PyPI Stats
                    response = requests.get("https://pypi.org/stats/")
                    if response.status_code == 200:
                        html = response.text
                        
                        # Extract additional popular packages
                        matches = re.findall(r'href="/project/([^/]+)/', html)
                        if matches:
                            additional_packages = list(set(matches))
                            top_pypi_packages.extend([p for p in additional_packages if p not in top_pypi_packages])
                except Exception as e:
                    print(f"Warning: Failed to get additional packages: {str(e)}")
                
                # Remove duplicates and save
                package_names = list(dict.fromkeys(top_pypi_packages))  # preserve order
                
                if package_names:
                    print(f"Using {len(package_names)} popular PyPI packages")
                    
                    # Save the popular index for future use
                    save_json(package_names, popular_index_file)
                else:
                    print("Failed to determine popular packages")
                    print("Falling back to alphabetical package list...")
                    sort_by = None
        
        # If we're not sorting by popularity or it failed, use the default approach
        if sort_by != 'popularity' or not package_names:
            if os.path.exists(index_file) and os.path.getsize(index_file) > 0:
                print("Loading package list from cached index...")
                index_data = load_json(index_file)
                if index_data:
                    package_names = index_data
            else:
                print("Downloading PyPI package index...")
                
                try:
                    # PyPI provides a simple API for all projects
                    response = requests.get("https://pypi.org/simple/")
                    if response.status_code == 200:
                        # Parse the simple HTML response to extract package names
                        html = response.text
                        lines = html.split("\n")
                        for line in lines:
                            if 'href="/simple/' in line:
                                pkg = line.split('href="/simple/')[1].split('/')[0]
                                package_names.append(pkg)
                        
                        print(f"Found {len(package_names)} PyPI packages")
                        
                        # Save the index for future use
                        save_json(package_names, index_file)
                    else:
                        print(f"Error fetching package list: HTTP {response.status_code}")
                
                except Exception as e:
                    print(f"Error downloading package index: {str(e)}")
        
        # Limit the number of packages
        package_names = package_names[:limit]
        print(f"Processing {len(package_names)} PyPI packages...")
        
        # Download the packages
        self.download_packages(package_names, resume)

def download_data():
    """Legacy method for backward compatibility"""
    downloader = PackageDownloader(output_dir=os.path.join("data", "pypi"))
    downloader.download_bulk(limit=100)
