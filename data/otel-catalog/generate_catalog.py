"""Build a bounded catalog from reviewed, pinned upstream connection configuration."""
from pathlib import Path
import json
import yaml

ROOT=Path(__file__).resolve().parent
REPO='https://github.com/open-telemetry/opentelemetry-demo'
COMMIT='d5e2bd7d51a042c279bc3dd50389de20ce92f140'
services={
 'frontend': 'Shop frontend', 'cart': 'Shopping cart', 'checkout': 'Order checkout',
 'product-catalog': 'Product catalog', 'payment': 'Payment', 'shipping': 'Shipping',
 'currency': 'Currency conversion', 'recommendation': 'Product recommendations',
 'email': 'Email notifications', 'quote': 'Shipping quote',
}
resources={'astronomy-db':'PostgreSQL database','valkey-cart':'Valkey cart cache'}
teams={'simulated-commerce-team':'Synthetic ServiceImpact demo owner; not an OpenTelemetry team',
       'simulated-platform-team':'Synthetic ServiceImpact demo owner; not an OpenTelemetry team'}
# Each key identifies an endpoint actually configured for the source service.
# This establishes a configured connection, not an observed call or mandatory failure propagation.
relations=[
 ('frontend','cart','CART_ADDR','compose.yaml:frontend.environment.CART_ADDR; .env:CART_ADDR'),
 ('frontend','checkout','CHECKOUT_ADDR','compose.yaml:frontend.environment.CHECKOUT_ADDR; .env:CHECKOUT_ADDR'),
 ('frontend','currency','CURRENCY_ADDR','compose.yaml:frontend.environment.CURRENCY_ADDR; .env:CURRENCY_ADDR'),
 ('frontend','product-catalog','PRODUCT_CATALOG_ADDR','compose.yaml:frontend.environment.PRODUCT_CATALOG_ADDR; .env:PRODUCT_CATALOG_ADDR'),
 ('frontend','recommendation','RECOMMENDATION_ADDR','compose.yaml:frontend.environment.RECOMMENDATION_ADDR; .env:RECOMMENDATION_ADDR'),
 ('frontend','shipping','SHIPPING_ADDR','compose.yaml:frontend.environment.SHIPPING_ADDR; .env:SHIPPING_ADDR'),
 ('checkout','cart','CART_ADDR','compose.yaml:checkout.environment.CART_ADDR; .env:CART_ADDR'),
 ('checkout','currency','CURRENCY_ADDR','compose.yaml:checkout.environment.CURRENCY_ADDR; .env:CURRENCY_ADDR'),
 ('checkout','email','EMAIL_ADDR','compose.yaml:checkout.environment.EMAIL_ADDR; .env:EMAIL_ADDR'),
 ('checkout','payment','PAYMENT_ADDR','compose.yaml:checkout.environment.PAYMENT_ADDR; .env:PAYMENT_ADDR'),
 ('checkout','product-catalog','PRODUCT_CATALOG_ADDR','compose.yaml:checkout.environment.PRODUCT_CATALOG_ADDR; .env:PRODUCT_CATALOG_ADDR'),
 ('checkout','shipping','SHIPPING_ADDR','compose.yaml:checkout.environment.SHIPPING_ADDR; .env:SHIPPING_ADDR'),
 ('recommendation','product-catalog','PRODUCT_CATALOG_ADDR','compose.yaml:recommendation.environment.PRODUCT_CATALOG_ADDR; .env:PRODUCT_CATALOG_ADDR'),
 ('shipping','quote','QUOTE_ADDR','compose.yaml:shipping.environment.QUOTE_ADDR; .env:QUOTE_ADDR'),
 ('cart','valkey-cart','VALKEY_ADDR','compose.yaml:cart.environment.VALKEY_ADDR; .env:VALKEY_ADDR'),
 ('product-catalog','astronomy-db','DB_CONNECTION_STRING','compose.yaml:product-catalog.environment.DB_CONNECTION_STRING; .env:POSTGRES_HOST'),
]
def cid(name): return 'component:default/'+name
def rid(name): return 'resource:default/'+name
def tid(name): return 'group:default/'+name
api='backstage.io/v1alpha1'
docs=[]
for name,description in services.items():
 owner='simulated-platform-team' if name in ('cart','product-catalog') else 'simulated-commerce-team'
 dependencies=[(rid(dst) if dst in resources else cid(dst)) for src,dst,_,_ in relations if src==name]
 document={'apiVersion':api,'kind':'Component','metadata':{'name':name,'namespace':'default','description':description},'spec':{'type':'service','owner':tid(owner),'dependsOn':dependencies}}
 docs.append(('components',name,document))
for name,description in resources.items():
 docs.append(('resources',name,{'apiVersion':api,'kind':'Resource','metadata':{'name':name,'namespace':'default','description':description},'spec':{'type':'database' if name=='astronomy-db' else 'cache'}}))
for name,description in teams.items():
 docs.append(('groups',name,{'apiVersion':api,'kind':'Group','metadata':{'name':name,'namespace':'default','description':description},'spec':{'type':'team'}}))
for folder,name,doc in docs:
 (ROOT/folder/(name+'.yaml')).write_text(yaml.safe_dump(doc,sort_keys=False,allow_unicode=True),encoding='utf-8')
(ROOT/'catalog.yaml').write_text(yaml.safe_dump_all([x[2] for x in docs],sort_keys=False,allow_unicode=True,explicit_start=True),encoding='utf-8')
records=[]
for src,dst,key,location in relations:
 records.append({'source_entity':cid(src),'target_entity':rid(dst) if dst in resources else cid(dst),'relation_type':'DEPENDS_ON','upstream_repository':REPO,'upstream_commit':COMMIT,'evidence_file':'compose.yaml; .env','evidence_location':location,'evidence_type':'B: deployment connection configuration','mapping_explanation':f'{src} is configured with {key} pointing at {dst}; not a trace or guaranteed runtime propagation.','confidence':'configured endpoint; actual call not observed','synthetic':False})
for folder,name,doc in docs:
 if folder=='components':
  records.append({'source_entity':cid(name),'target_entity':doc['spec']['owner'],'relation_type':'OWNED_BY','upstream_repository':None,'upstream_commit':None,'evidence_file':'ServiceImpact synthetic annotation','evidence_location':'local generated catalog','evidence_type':'D: simulated owner','mapping_explanation':'Demo assignment; not upstream ownership.','confidence':'synthetic','synthetic':True})
for svc,rbook in [('product-catalog','postgresql-triage'),('cart','valkey-triage')]:
 records.append({'source_entity':cid(svc),'target_entity':'runbook:default/'+rbook,'relation_type':'HAS_RUNBOOK','upstream_repository':None,'upstream_commit':None,'evidence_file':'ServiceImpact locally authored demonstration runbook','evidence_location':'local dataset README','evidence_type':'D: simulated operations material','mapping_explanation':'Demo runbook attached by ServiceImpact, not an upstream artifact.','confidence':'synthetic','synthetic':True})
(ROOT/'provenance/edges.json').write_text(json.dumps(records,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('entities',len(docs),'dependencies',len(relations),'all edges',len(records))
