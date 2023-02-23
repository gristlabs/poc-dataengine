/**
 * Utility for creating documents for testing.
 *
 * A directory containing the following CSV files must be specified:
 *   sales_records.csv
 *     Order ID - Int
 *     Country - Text
 *     Order Date - Date
 *     Units Sold - Int
 *     Unit Price - Numeric
 *     Unit Cost - Numeric
 *
 *   countries.csv
 *     Name - Text
 *     Continent - Text
 *     Region - Text
 *     GNP - Numeric
 *
 * Environment variable GRIST_API_KEY must be set to specify the user that
 * will run the commands in this script.
 *
 * Usage:
 * - Create document populated with data from `data/`.
 *     ts-node test/utils/createTestDoc.ts data/
 */

import axios, {AxiosRequestConfig} from 'axios';
import * as fs from 'fs';
import Papa from 'papaparse';

const apiKey = process.env.GRIST_API_KEY || '5ce4f08a1ed8469a0cb3abc96c4d0107b90d0d11';
if (!apiKey) {
  throw new Error('GRIST_API_KEY not set');
}

const apiUrl = 'http://localhost:8080/o/docs/api';

// Configuration for API calls.
const config: AxiosRequestConfig = {
  headers: {Authorization: `Bearer ${apiKey}`},
};

const salesRecordsColumns = new Map([
  ['Order ID', {
    id: 'OrderID',
    fields: {
      label: 'Order ID',
      type: 'Int',
    },
  }],
  ['Country', {
    id: 'Country',
    fields: {
      label: 'Country',
      type: 'Text',
    },
  }],
  ['Order Date', {
    id: 'OrderDate',
    fields: {
      label: 'Order Date',
      type: 'Date',
      widgetOptions: "{\"widget\":\"TextBox\",\"dateFormat\"" +
        ":\"MM-DD-YYYY\",\"isCustomDateFormat\":false,\"alignment\":\"left\"}",
    },
  }],
  ['Units Sold', {
    id: 'UnitsSold',
    fields: {
      label: 'Units Sold',
      type: 'Int',
    },
  }],
  ['Unit Price', {
    id: 'UnitPrice',
    fields: {
      label: 'Unit Price',
      type: 'Numeric',
    },
  }],
  ['Unit Cost', {
    id: 'UnitCost',
    fields: {
      label: 'Unit Cost',
      type: 'Numeric',
    },
  }],
  ['Total Revenue', {
    id: 'TotalRevenue',
    fields: {
      label: 'Total Revenue',
      type: 'Numeric',
      isFormula: true,
      formula: '$UnitsSold * $UnitPrice',
    },
  }],
  ['Total Cost', {
    id: 'TotalCost',
    fields: {
      label: 'Total Cost',
      type: 'Numeric',
      isFormula: true,
      formula: '$UnitsSold * $UnitCost',
    },
  }],
  ['Total Profit', {
    id: 'TotalProfit',
    fields: {
      label: 'Total Profit',
      type: 'Numeric',
      isFormula: true,
      formula: '$TotalRevenue - $TotalCost',
    },
  }],
  ['Previous Order', {
    id: 'PreviousOrder',
    fields: {
      label: 'Previous Order',
      type: 'Ref:SalesRecords',
      isFormula: true,
      formula: 'SalesRecords.lookupOne(id=($id-1))',
    },
  }],
  ['Country Reference', {
    id: 'CountryReference',
    fields: {
      label: 'Country Reference',
      type: 'Ref:Countries',
      isFormula: true,
      formula: 'Countries.lookupOne(Name=$Country)',
    },
  }],
  ['Planet Radius Miles', {
    id: 'PlanetRadiusMiles',
    fields: {
      label: 'Planet Radius Miles',
      type: 'Numeric',
      isFormula: true,
      formula: '$CountryReference.ContinentReference.PlanetReference.RadiusMiles',
    },
  }],
]);

const salesRecordsDataColumns = [
  'Order ID',
  'Country',
  'Order Date',
  'Units Sold',
  'Unit Price',
  'Unit Cost',
];

const countriesColumns = new Map([
  ['Name', {
    id: 'Name',
    fields: {
      label: 'Name',
      type: 'Text',
    },
  }],
  ['Continent', {
    id: 'Continent',
    fields: {
      label: 'Continent',
      type: 'Text',
    },
  }],
  ['Region', {
    id: 'Region',
    fields: {
      label: 'Region',
      type: 'Text',
    },
  }],
  ['GNP', {
    id: 'GNP',
    fields: {
      label: 'GNP',
      type: 'Numeric',
    },
  }],
  ['Continent Reference', {
    id: 'ContinentReference',
    fields: {
      label: 'Continent Reference',
      type: 'Ref:Continents',
      isFormula: true,
      formula: 'Continents.lookupOne(Name=$Continent)',
    },
  }]
]);

const countriesDataColumns = [
  'Name',
  'Continent',
  'Region',
  'GNP',
];

async function createDocument(): Promise<string> {
  console.log(`Creating document`);
  let resp = await axios.get(`${apiUrl}/orgs/current/workspaces`, config);
  const homeWs = resp.data.find((ws: any) => ws.name === 'Home');
  resp = await axios.post(`${apiUrl}/workspaces/${homeWs.id}/docs`, {
    name: 'Sales Records',
  }, config);
  return resp.data;
}

async function createTables(docId: string) {
  console.log(`Creating tables`);
  await axios.post(`${apiUrl}/docs/${docId}/tables`, {
    tables: [
      {
        id: 'Planets',
        columns: [
          {
            id: 'Name',
            fields: {
              label: 'Name',
              type: 'Text',
            },
          },
          {
            id: 'RadiusMiles',
            fields: {
              label: 'Radius Miles',
              type: 'Numeric',
            },
          },
        ],
      },
      {
        id: 'Continents',
        columns: [
          {
            id: 'Name',
            fields: {
              label: 'Name',
              type: 'Text',
            },
          },
          {
            id: 'Planet',
            fields: {
              label: 'Name',
              type: 'Text',
            },
          },
          {
            id: 'PlanetReference',
            fields: {
              label: 'Planet Reference',
              type: 'Ref:Planets',
              isFormula: true,
              formula: 'Planets.lookupOne(Name=$Planet)',
            },
          }
        ],
      },
      {
        id: 'Countries',
        columns: [
          ...[...countriesColumns.entries()].map(([, col]) => col),
        ],
      },
      {
        id: 'SalesRecords',
        columns: [
          ...[...salesRecordsColumns.entries()].map(([, col]) => col),
        ],
      }
    ]
  }, config);
}

async function populateTables(docId: string, directory: string) {
  console.log(`Populating tables`);
  await axios.post(`${apiUrl}/docs/${docId}/tables/Planets/records`, {
    records: [
      {
        fields: {
          Name: 'Earth',
          RadiusMiles: 3958.8,
        },
      },
      {
        fields: {
          Name: 'Jupiter',
          RadiusMiles: 43441,
        },
      },
      {
        fields: {
          Name: 'Uranus',
          RadiusMiles: 15759,
        },
      },
      {
        fields: {
          Name: 'Mars',
          RadiusMiles: 2106.1,
        },
      },
      {
        fields: {
          Name: 'Venus',
          RadiusMiles: 3760.4,
        },
      },
      {
        fields: {
          Name: 'Neptune',
          RadiusMiles: 15299,
        },
      },
    ]
  }, config);

  await axios.post(`${apiUrl}/docs/${docId}/tables/Continents/records`, {
    records: [
      {
        fields: {
          Name: 'North America',
          Planet: 'Earth',
        },
      },
      {
        fields: {
          Name: 'South America',
          Planet: 'Earth',
        },
      },
      {
        fields: {
          Name: 'Europe',
          Planet: 'Earth',
        },
      },
      {
        fields: {
          Name: 'Asia',
          Planet: 'Earth',
        },
      },
      {
        fields: {
          Name: 'Antarctica',
          Planet: 'Earth',
        },
      },
      {
        fields: {
          Name: 'Africa',
          Planet: 'Earth',
        },
      },
      {
        fields: {
          Name: 'Australia',
          Planet: 'Earth',
        },
      }
    ]
  }, config);

  directory = directory.endsWith('/') ? directory : directory + '/';
  const countriesData = fs.readFileSync(directory + 'countries.csv').toString();
  await new Promise(resolve => {
    Papa.parse(countriesData, {
      header: true,
      skipEmptyLines: true,
      complete: async (results) => {
        await axios.post(`${apiUrl}/docs/${docId}/tables/Countries/records`, {
          records: [
            ...results.data.map((row) => {
              const record = {fields: {} as Record<string, string>};
              for (const column of countriesDataColumns) {
                record.fields[countriesColumns.get(column)!.id] = (row as Record<string, string>)[column];
              }
              return record;
            }),
          ]
        }, config);
        resolve(undefined);
      },
    });
  });

  const salesRecordsData = fs.readFileSync(directory + 'sales_records.csv').toString();
  const chunks: Record<string, string>[][] = [];
  await new Promise(resolve => {
    Papa.parse(salesRecordsData, {
      header: true,
      skipEmptyLines: true,
      chunkSize: 512 * 512,
      chunk: (results: any) => chunks.push(results.data),
      complete: () => resolve(undefined),
    });
  });

  let max = 10;
  for (const chunk of chunks) {
    max--;
    if (max < 0) {
      break;
    }
    await axios.post(`${apiUrl}/docs/${docId}/tables/SalesRecords/records`, {
      records: [
        ...chunk.map((row) => {
          const record = {fields: {} as Record<string, string>};
          for (const column of salesRecordsDataColumns) {
            record.fields[salesRecordsColumns.get(column)!.id] = row[column];
          }
          return record;
        }),
      ]
    }, config);
  }
}

async function main() {
  const directory = './data';
  if (!directory) {
    console.log('Usage: ts-node test/utils/createTestDoc.ts data/');
    return;
  }

  const docId = await createDocument();
  await createTables(docId);
  await populateTables(docId, directory);
}

main().catch(e => {
  console.log(e);
});
