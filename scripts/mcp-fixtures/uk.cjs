const axios = require('axios');
const esef = axios.defaults.adapter;
axios.defaults.adapter = async (config) => {
  const url = new URL(config.url);
  if (url.host !== 'api.company-information.service.gov.uk')
    return esef(config);
  if (config.auth?.username !== 'fixture-only')
    throw Error('Missing fixture key');
  const company_number = '00445790';
  switch (url.pathname) {
    case '/search/companies':
      return { data: { items: [{ company_number, title: 'Fixture' }] } };
    case '/company/00445790':
      return { data: { company_number, company_name: 'Fixture' } };
    case '/company/00445790/filing-history':
      return {
        data: {
          items: [
            {
              transaction_id: 'fixture',
              category: 'accounts',
              date: '2024-12-15',
            },
          ],
        },
      };
    default:
      throw Error('Unexpected Companies House path');
  }
};
