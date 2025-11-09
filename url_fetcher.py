"""
URL content fetcher for downloading web pages.
"""
import requests
from bs4 import BeautifulSoup
from typing import Dict, Optional
from urllib.parse import urlparse
import mimetypes


def detect_file_extension(url: str, content_type: Optional[str] = None) -> str:
    """
    Detect file extension from URL or content type.
    
    Args:
        url: The URL
        content_type: HTTP Content-Type header
        
    Returns:
        File extension with dot (e.g., '.pdf', '.txt')
    """
    # Check URL path for extension
    path = urlparse(url).path
    if '.' in path.split('/')[-1]:
        ext = path.split('.')[-1].lower()
        if ext in ['pdf', 'doc', 'docx', 'md', 'txt']:
            return f'.{ext}'
    
    # Check content type
    if content_type:
        ext = mimetypes.guess_extension(content_type.split(';')[0].strip())
        if ext:
            return ext
    
    return '.txt'


def fetch_url_content(url: str, timeout: int = 30) -> Dict:
    """
    Fetch content from a URL and extract text.
    Handles special cases like Wikipedia articles and direct file downloads.
    
    Args:
        url: The URL to fetch
        timeout: Request timeout in seconds
        
    Returns:
        Dictionary with 'success', 'content', 'title', 'file_extension', 'error'
    """
    try:
        # Send GET request
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        response = requests.get(url, headers=headers, timeout=timeout)
        response.raise_for_status()
        
        content_type = response.headers.get('Content-Type', '')
        
        # Detect file extension
        file_extension = detect_file_extension(url, content_type)
        
        # If it's a direct file (PDF, DOC, etc.), return binary content
        if file_extension in ['.pdf', '.doc', '.docx']:
            return {
                'success': True,
                'content': response.content,  # Binary content
                'title': url.split('/')[-1].split('?')[0],
                'file_extension': file_extension,
                'is_binary': True,
                'error': None
            }
        
        # For HTML/text content, ensure UTF-8 decoding
        # Detect encoding from response or use UTF-8 as default
        detected_encoding = None
        
        # Try to detect encoding from Content-Type header
        if 'charset=' in content_type:
            try:
                detected_encoding = content_type.split('charset=')[-1].split(';')[0].strip()
            except:
                pass
        
        # If no encoding detected, try to detect from content
        if not detected_encoding:
            # Check for BOM or meta tags
            content_start = response.content[:1024]
            if content_start.startswith(b'\xef\xbb\xbf'):  # UTF-8 BOM
                detected_encoding = 'utf-8'
            elif b'charset=' in content_start:
                try:
                    charset_match = content_start.split(b'charset=')[1].split(b'"')[0].split(b"'")[0]
                    detected_encoding = charset_match.decode('ascii', errors='ignore').strip()
                except:
                    pass
        
        # Default to UTF-8
        if not detected_encoding or detected_encoding.lower() in ['iso-8859-1', 'windows-1252']:
            detected_encoding = 'utf-8'
        
        # Decode content with detected encoding
        try:
            html_content = response.content.decode(detected_encoding, errors='replace')
        except (UnicodeDecodeError, LookupError):
            # Fallback to UTF-8 with error replacement
            html_content = response.content.decode('utf-8', errors='replace')
        
        # Parse HTML - use html.parser to avoid encoding issues
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Extract title
        title = soup.title.string if soup.title else url.split('/')[-1]
        
        # Special handling for Wikipedia
        if 'wikipedia.org' in url.lower():
            # Extract only the article content
            content_div = soup.find('div', {'id': 'mw-content-text'})
            if content_div:
                # Remove unwanted elements
                for unwanted in content_div.find_all(['script', 'style', 'table', 'div.navbox', 
                                                      'div.reflist', 'div.infobox', 'sup.reference']):
                    unwanted.decompose()
                
                # Get paragraphs from the main content
                paragraphs = content_div.find_all('p')
                text = '\n\n'.join([p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True)])
            else:
                text = soup.get_text(separator='\n', strip=True)
        else:
            # Remove script and style elements
            for script in soup(['script', 'style', 'nav', 'footer', 'header']):
                script.decompose()
            
            # Get text content
            text = soup.get_text(separator='\n', strip=True)
        
        # Clean up extra whitespace
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        content = '\n'.join(lines)
        
        # Ensure content is proper unicode string
        if isinstance(content, bytes):
            content = content.decode('utf-8', errors='replace')
        
        # Normalize unicode characters
        import unicodedata
        content = unicodedata.normalize('NFC', content)
        
        return {
            'success': True,
            'content': content,
            'title': title,
            'file_extension': file_extension if file_extension != '.txt' else detect_file_extension(url),
            'is_binary': False,
            'error': None
        }
        
    except requests.exceptions.Timeout:
        return {
            'success': False,
            'content': None,
            'title': None,
            'file_extension': '.txt',
            'is_binary': False,
            'error': 'Request timeout - URL took too long to respond'
        }
    except requests.exceptions.RequestException as e:
        return {
            'success': False,
            'content': None,
            'title': None,
            'file_extension': '.txt',
            'is_binary': False,
            'error': f'Failed to fetch URL: {str(e)}'
        }
    except Exception as e:
        return {
            'success': False,
            'content': None,
            'title': None,
            'file_extension': '.txt',
            'is_binary': False,
            'error': f'Error processing content: {str(e)}'
        }

