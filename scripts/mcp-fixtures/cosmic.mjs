import axios from 'axios';

axios.defaults.adapter = async (request) => {
  if (!request.url.includes('/file_download/') || !request.auth?.username)
    throw Error('Expected authenticated file metadata request');
  return { data: { url: 'https://example.invalid/fixture' } };
};
