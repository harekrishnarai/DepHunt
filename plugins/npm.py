import os
import json
import time
import requests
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
        print(f"Downloading {len(package_names)} npm packages...")
        
        # Check for existing packages if resuming
        if resume:
            existing = set(f.split('.')[0] for f in os.listdir(self.metadata_dir) if f.endswith('.json'))
            package_names = [pkg for pkg in package_names if pkg not in existing]
            print(f"Resuming download: {len(package_names)} packages remaining")
        
        # Prepare URL list
        urls = [f"https://registry.npmjs.org/{pkg}" for pkg in package_names]
        
        # Process function for parallel download
        def process_package(url, data):
            pkg_name = url.split('/')[-1]
            filepath = os.path.join(self.metadata_dir, f"{pkg_name}.json")
            save_json(data, filepath)
            return pkg_name
        
        # Download in parallel
        successful, failed = parallel_download(urls, process_package, max_workers=self.concurrency)
        
        print(f"Downloaded {len(successful)} npm packages successfully")
        if failed:
            print(f"Failed to download {len(failed)} packages")
            # Save failed packages list for retry
            save_json({"failed_packages": failed}, os.path.join(self.index_dir, "failed_downloads.json"))
    
    def download_bulk(self, limit=1000, resume=False, sort_by=None):
        """Download bulk packages from npm
        
        Args:
            limit (int): Maximum number of packages to download
            resume (bool): Whether to resume a previous download
            sort_by (str, optional): How to sort packages ('popularity', None)
        """
        registry_url = "https://replicate.npmjs.com/_all_docs"
        index_file = os.path.join(self.index_dir, "npm_packages_index.json")
        progress_file = os.path.join(self.index_dir, "bulk_progress.json")
        popular_index_file = os.path.join(self.index_dir, "npm_popular_packages_index.json")
        
        # Get or load package list
        package_names = []
        
        # Handle popularity sorting separately
        if sort_by == 'popularity':
            if os.path.exists(popular_index_file) and os.path.getsize(popular_index_file) > 0:
                print("Loading popular npm packages from cached index...")
                index_data = load_json(popular_index_file)
                if index_data:
                    package_names = index_data
            else:
                print("Downloading npm popular packages list...")
                
                # Method 1: Use npm's download count API
                try:
                    # First try to get most downloaded packages from API
                    response = requests.get("https://api.npmjs.org/downloads/point/last-month/")
                    if response.status_code == 200:
                        data = response.json()
                        if isinstance(data, dict) and "downloads" in data:
                            # Sometimes npm provides aggregate data that we can parse
                            pass
                except Exception as e:
                    print(f"Warning: Failed to get download counts: {str(e)}")
                
                # Method 2: Use a curated list of top npm packages
                top_npm_packages = [
                    "react", "react-dom", "lodash", "express", "webpack", "axios", 
                    "moment", "typescript", "next", "vue", "redux", "jquery", "jest",
                    "react-router", "react-router-dom", "eslint", "babel-core", "chalk",
                    "commander", "prop-types", "core-js", "react-redux", "request", "fs-extra",
                    "classnames", "debug", "aws-sdk", "dotenv", "uuid", "styled-components",
                    "body-parser", "babel-preset-env", "babel-preset-react", "yargs", "redux-thunk",
                    "prettier", "mongoose", "webpack-dev-server", "babel-loader", "rimraf",
                    "inquirer", "socket.io", "cross-env", "cheerio", "rxjs", "webpack-cli", 
                    "babel-eslint", "node-fetch", "bluebird", "react-scripts", "enzyme", "sass",
                    "antd", "ramda", "tailwindcss", "chokidar", "formik", "color", "puppeteer", 
                    "react-bootstrap", "graphql", "semver", "cors", "bootstrap", "cookie-parser",
                    "winston", "bcrypt", "compression", "material-ui", "knex", "immutable", "redux-saga",
                    "mocha", "pg", "sequelize", "jsonwebtoken", "qs", "morgan", "react-native",
                    "husky", "postcss", "minimist", "firebase", "shelljs", "webpack-merge", "execa",
                    "object-assign", "apollo-client", "react-transition-group", "mongodb", "query-string",
                    "nodemon", "validator", "apollo-server", "history", "superagent", "glob",
                    "helmet", "redux-form", "react-helmet", "glob-promise", "marked"
                ]
                
                # Method 3: Try to get npm registry stars/downloads from different sources
                try:
                    # Try to fetch packages from npms.io which has popularity metrics
                    response = requests.get("https://api.npms.io/v2/search?q=popularity:>=0.5&size=250")
                    if response.status_code == 200:
                        data = response.json()
                        if "results" in data:
                            npms_packages = [pkg["package"]["name"] for pkg in data["results"]]
                            top_npm_packages.extend([p for p in npms_packages if p not in top_npm_packages])
                except Exception as e:
                    print(f"Warning: Failed to get additional packages: {str(e)}")
                
                package_names = list(dict.fromkeys(top_npm_packages))  # Remove duplicates while preserving order
                
                if package_names:
                    print(f"Using {len(package_names)} popular npm packages")
                    
                    # Save the popular index for future use
                    save_json(package_names, popular_index_file)
                else:
                    print("Failed to determine popular packages")
                    print("Falling back to alphabetical package list...")
                    sort_by = None
        
        # If we're not sorting by popularity or popularity sorting failed, use the default approach
        if sort_by != 'popularity' or not package_names:
            # Check for existing progress
            start_after = None
            if resume and os.path.exists(progress_file):
                progress_data = load_json(progress_file)
                if progress_data and "last_key" in progress_data:
                    start_after = progress_data["last_key"]
                    print(f"Resuming bulk download from package: {start_after}")
            
            if os.path.exists(index_file) and os.path.getsize(index_file) > 0:
                print("Loading package list from cached index...")
                index_data = load_json(index_file)
                if index_data and "rows" in index_data:
                    package_names = [row["id"] for row in index_data["rows"]]
            else:
                print("Downloading npm package index (this may take a while)...")
                
                # NPM has a large registry, so we need to paginate
                total_packages = []
                current_key = start_after
                
                while len(total_packages) < limit:
                    params = {"limit": 1000}
                    if current_key:
                        params["startkey"] = f'"{current_key}"'
                        params["skip"] = 1
                    
                    try:
                        response = requests.get(registry_url, params=params)
                        if response.status_code != 200:
                            print(f"Error fetching package list: HTTP {response.status_code}")
                            break
                        
                        data = response.json()
                        if not data.get("rows"):
                            print("No more packages available")
                            break
                        
                        batch_packages = [row["id"] for row in data["rows"]]
                        total_packages.extend(batch_packages)
                        
                        # Save progress
                        current_key = batch_packages[-1]
                        save_json({"last_key": current_key}, progress_file)
                        
                        print(f"Retrieved {len(total_packages)} packages so far...")
                        
                        # Avoid rate limiting
                        time.sleep(1)
                        
                    except Exception as e:
                        print(f"Error downloading package index: {str(e)}")
                        break
                
                # Save the index for future use
                save_json({"rows": [{"id": pkg} for pkg in total_packages]}, index_file)
                package_names = total_packages
        
        # Limit the number of packages
        package_names = package_names[:limit]
        print(f"Processing {len(package_names)} npm packages...")
        
        # Download the packages
        self.download_packages(package_names, resume)

def download_data():
    """Legacy method for backward compatibility"""
    downloader = PackageDownloader(output_dir=os.path.join("data", "npm"))
    downloader.download_bulk(limit=100)
