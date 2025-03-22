import os
import json
import time
import requests
import xml.etree.ElementTree as ET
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
        print(f"Downloading {len(package_names)} Maven packages...")
        
        # Check for existing packages if resuming
        if resume:
            existing = set(f.split('.')[0] for f in os.listdir(self.metadata_dir) if f.endswith('.json'))
            package_names = [pkg for pkg in package_names if pkg not in existing]
            print(f"Resuming download: {len(package_names)} packages remaining")
        
        successful = []
        failed = []
        
        # Maven packages require different handling than npm/pypi
        for package in tqdm(package_names, desc="Downloading Maven packages"):
            try:
                # For Maven, package names are typically in group:artifact format
                if ":" in package:
                    group_id, artifact_id = package.split(":")
                    group_path = group_id.replace(".", "/")
                    
                    # First get the maven-metadata.xml to find latest version
                    metadata_url = f"https://repo1.maven.org/maven2/{group_path}/{artifact_id}/maven-metadata.xml"
                    metadata_response = requests.get(metadata_url)
                    
                    if metadata_response.status_code != 200:
                        failed.append(package)
                        continue
                    
                    # Parse XML to find latest version
                    root = ET.fromstring(metadata_response.text)
                    latest_version = root.find(".//release").text if root.find(".//release") is not None else root.find(".//version").text
                    
                    # Get the POM file for the latest version
                    pom_url = f"https://repo1.maven.org/maven2/{group_path}/{artifact_id}/{latest_version}/{artifact_id}-{latest_version}.pom"
                    pom_response = requests.get(pom_url)
                    
                    if pom_response.status_code != 200:
                        failed.append(package)
                        continue
                    
                    # Convert the package data to JSON format
                    package_data = {
                        "group_id": group_id,
                        "artifact_id": artifact_id,
                        "latest_version": latest_version,
                        "pom_content": pom_response.text
                    }
                    
                    # Save as JSON
                    filepath = os.path.join(self.metadata_dir, f"{group_id}_{artifact_id}.json")
                    save_json(package_data, filepath)
                    successful.append(package)
                else:
                    # Handle incorrect format
                    print(f"Invalid Maven package format: {package}, expected 'group:artifact'")
                    failed.append(package)
            
            except Exception as e:
                print(f"Error downloading Maven package {package}: {str(e)}")
                failed.append(package)
        
        print(f"Downloaded {len(successful)} Maven packages successfully")
        if failed:
            print(f"Failed to download {len(failed)} packages")
            save_json({"failed_packages": failed}, os.path.join(self.index_dir, "failed_downloads.json"))
    
    def download_bulk(self, limit=1000, resume=False, sort_by=None):
        """Download bulk packages from Maven Central
        
        Args:
            limit (int): Maximum number of packages to download
            resume (bool): Whether to resume a previous download
            sort_by (str, optional): How to sort packages ('popularity', None)
        """
        index_file = os.path.join(self.index_dir, "maven_packages_index.json")
        popular_index_file = os.path.join(self.index_dir, "maven_popular_packages_index.json")
        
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
                print("Downloading Maven popular packages list...")
                
                # For Maven, we'll use multiple approaches to identify popular packages
                
                # Method 1: Use a curated list of top Maven packages
                top_maven_packages = [
                    "org.springframework:spring-core", "org.springframework.boot:spring-boot",
                    "com.fasterxml.jackson.core:jackson-databind", "org.apache.commons:commons-lang3",
                    "junit:junit", "org.slf4j:slf4j-api", "log4j:log4j", "commons-io:commons-io",
                    "org.projectlombok:lombok", "com.google.guava:guava", "org.hibernate:hibernate-core",
                    "org.mockito:mockito-core", "org.junit.jupiter:junit-jupiter-api",
                    "org.apache.httpcomponents:httpclient", "com.google.code.gson:gson",
                    "org.apache.logging.log4j:log4j-core", "com.squareup.okhttp3:okhttp",
                    "org.testng:testng", "commons-codec:commons-codec", "mysql:mysql-connector-java",
                    "org.postgresql:postgresql", "org.apache.tomcat.embed:tomcat-embed-core",
                    "org.springframework:spring-webmvc", "javax.servlet:javax.servlet-api",
                    "org.yaml:snakeyaml", "ch.qos.logback:logback-classic", "org.apache.maven:maven-core",
                    "org.springframework:spring-jdbc", "org.springframework.security:spring-security-core",
                    "org.apache.commons:commons-collections4", "org.apache.poi:poi",
                    "org.springframework:spring-context", "io.netty:netty-all", "org.apache.kafka:kafka-clients",
                    "org.hamcrest:hamcrest-core", "com.zaxxer:HikariCP", "io.springfox:springfox-swagger2",
                    "org.quartz-scheduler:quartz", "redis.clients:jedis", "org.assertj:assertj-core",
                    "jakarta.validation:jakarta.validation-api", "org.mybatis:mybatis",
                    "com.google.protobuf:protobuf-java", "org.elasticsearch:elasticsearch",
                    "org.springframework:spring-test", "org.thymeleaf:thymeleaf"
                ]
                
                # Method 2: Try to get popular Maven packages from search API with download stats
                try:
                    # Use the Maven search API to find popular artifacts
                    search_url = "https://search.maven.org/solrsearch/select?q=g:org.springframework&rows=100&wt=json&core=gav"
                    response = requests.get(search_url)
                    
                    if response.status_code == 200:
                        data = response.json()
                        docs = data.get("response", {}).get("docs", [])
                        
                        for doc in docs:
                            g = doc.get("g")
                            a = doc.get("a")
                            if g and a:
                                pkg_id = f"{g}:{a}"
                                if pkg_id not in top_maven_packages:
                                    top_maven_packages.append(pkg_id)
                
                except Exception as e:
                    print(f"Warning: Failed to get additional packages: {str(e)}")
                
                # Save the results
                if top_maven_packages:
                    package_names = top_maven_packages
                    print(f"Using {len(package_names)} popular Maven packages")
                    
                    # Save the popular index for future use
                    save_json(package_names, popular_index_file)
                else:
                    print("Failed to determine popular packages")
                    print("Falling back to standard package list...")
                    sort_by = None
        
        # If we're not sorting by popularity or popularity sorting failed, use the default approach
        if sort_by != 'popularity' or not package_names:
            if os.path.exists(index_file) and os.path.getsize(index_file) > 0:
                print("Loading package list from cached index...")
                index_data = load_json(index_file)
                if index_data:
                    package_names = index_data
            else:
                print("Downloading Maven package index...")
                
                # Maven doesn't have a simple API for all packages
                # We'll use the search API to get popular packages
                try:
                    # Start with some popular groups
                    popular_groups = [
                        "org.apache", "com.google", "org.springframework",
                        "io.quarkus", "org.hibernate", "com.fasterxml.jackson",
                        "org.junit", "io.micronaut", "org.slf4j"
                    ]
                    
                    for group in tqdm(popular_groups, desc="Fetching group artifacts"):
                        # Search for artifacts in this group
                        search_url = f"https://search.maven.org/solrsearch/select?q=g:{group}&rows=1000&wt=json"
                        response = requests.get(search_url)
                        
                        if response.status_code == 200:
                            data = response.json()
                            docs = data.get("response", {}).get("docs", [])
                            
                            for doc in docs:
                                g = doc.get("g")
                                a = doc.get("a")
                                if g and a:
                                    package_names.append(f"{g}:{a}")
                            
                            time.sleep(1)  # Avoid rate limiting
                    
                    # Save the index for future use
                    save_json(package_names, index_file)
                    print(f"Found {len(package_names)} Maven packages")
                
                except Exception as e:
                    print(f"Error downloading package index: {str(e)}")
        
        # Limit the number of packages
        package_names = package_names[:limit]
        print(f"Processing {len(package_names)} Maven packages...")
        
        # Download the packages
        self.download_packages(package_names, resume)

def download_data():
    """Legacy method for backward compatibility"""
    downloader = PackageDownloader(output_dir=os.path.join("data", "maven"))
    downloader.download_bulk(limit=100)
