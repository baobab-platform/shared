import assert from "node:assert/strict";
import {test} from "node:test";
import {readFileSync} from "node:fs";
import {resolve} from "node:path";
import {fileURLToPath} from "node:url";
import {externalPackages,failureHint,bootstrap} from "./bootstrap.mjs";

const root=resolve(fileURLToPath(new URL("../..",import.meta.url)));
const config=JSON.parse(readFileSync(resolve(root,".devcontainer/devcontainer.json"),"utf8"));
const manifest=JSON.parse(readFileSync(resolve(root,"package.json"),"utf8"));
const catalogue=JSON.parse(readFileSync(resolve(root,".baobab/environment-profiles.json"),"utf8"));
const environment=readFileSync(resolve(root,".baobab/environment.yaml"),"utf8");
const nodePin=readFileSync(resolve(root,".node-version"),"utf8").trim();
const image="ghcr.io/baobab-platform/baobab-dev:1.4.4-frontend@sha256:1b3165067912eacbca96b576efb67e0428850b1ff1a953aa9013127a01635371";

test("v1.4.4 frontend pin matches Shared's declared environment and project toolchain",()=>{
  assert.equal(config.image,image);
  assert.equal(catalogue.profiles.frontend.minimum_version,"1.4.4");
  assert.equal(environment.includes('profile: frontend'),true);
  assert.equal(environment.includes('minimum_version: "1.4.4-frontend"'),true);
  for(const capability of ["languages.node","package_managers.pnpm","development.github_cli","frontend_tooling.turbo"]){
    assert.ok(catalogue.profiles.frontend.capabilities.includes(capability),capability);
    assert.ok(environment.includes("- "+capability),capability);
  }
  assert.equal(nodePin,"24.21.0");
  assert.equal(manifest.engines.node,">=24");
  assert.equal(manifest.packageManager,"pnpm@11.24.0");
  assert.equal(manifest.devDependencies.turbo,"2.11.10");
});

test("startup retains credential-free checks and user-scoped package authentication",()=>{
  assert.equal(config.remoteUser,"vscode");
  assert.equal(config.waitFor,"postCreateCommand");
  assert.equal(config.updateContentCommand,"node --test scripts/codespaces/*.node.mjs");
  assert.equal(config.postCreateCommand,"baobab-verify --contract");
  assert.equal(config.postStartCommand,"node scripts/codespaces/private-npm.mjs");
  assert.doesNotMatch(config.updateContentCommand,/install|private-npm|bootstrap/);
  assert.doesNotMatch(config.postCreateCommand,/install|private-npm|bootstrap/);
  assert.deepEqual(config.forwardPorts,[]);
  assert.equal(config.otherPortsAttributes.visibility,"private");
  assert.equal(config.containerEnv.GITHUB_TOKEN,undefined);
  assert.equal(config.containerEnv.BAOBAB_PACKAGES_READ_TOKEN,undefined);
  assert.deepEqual(Object.keys(config.customizations.codespaces.repositories).sort(),["baobab-platform/baobab-dev"]);
  for(const x of Object.values(config.customizations.codespaces.repositories)){
    assert.deepEqual(x.permissions,{contents:"read",packages:"read"});
  }
});

test("all off-workspace organisation versions immutable",()=>{
  const packages=externalPackages([manifest]);
  assert.equal(packages.length,0);
  assert.ok(packages.every(([n,v])=>n.startsWith("@baobab-platform/") && /^\d+\.\d+\.\d+/.test(v)));
  assert.throws(()=>externalPackages([{name:"foo",dependencies:{"@baobab-platform/x":"^0.3.1"}}]),/non-immutable/);
  assert.deepEqual(externalPackages([{name:"@baobab-platform/x",dependencies:{"@baobab-platform/x":"workspace:^"}}]),[]);
});

test("registry errors redacted",()=>{
  for(const [input,expected] of [["ERR_PNPM_FETCH_403 hidden-CANARY","403"],["E401 hidden-CANARY","401"],["HTTP 404 hidden-CANARY","404"],["ENOTFOUND hidden-CANARY","network"]]){
    assert.ok(failureHint(input).includes(expected));
    assert.ok(!failureHint(input).includes("CANARY"));
  }
});

test("refuse tokenless external package or nonmatching runtime before install",()=>{
  const manifests=[{name:"external-fixture",dependencies:{"@baobab-platform/experience-ui":"0.3.1"}}];
  let calls=0;
  const options={manifests,runtime:"24.21.0",run:()=>{calls++;return {status:0,stdout:"11.24.0"};},log:()=>{},error:()=>{}};
  const prev=process.env.GITHUB_TOKEN,secret=process.env.BAOBAB_PACKAGES_READ_TOKEN;
  delete process.env.GITHUB_TOKEN;
  delete process.env.BAOBAB_PACKAGES_READ_TOKEN;
  try{
    assert.equal(bootstrap(options),2);
    assert.equal(calls,0);
    assert.equal(bootstrap({...options,runtime:"22.10.0"}),2);
  }finally{
    if(prev===undefined)delete process.env.GITHUB_TOKEN;else process.env.GITHUB_TOKEN=prev;
    if(secret===undefined)delete process.env.BAOBAB_PACKAGES_READ_TOKEN;else process.env.BAOBAB_PACKAGES_READ_TOKEN=secret;
  }
});

test("publisher workspace links never fetch an already-declared local package",()=>{
  assert.deepEqual(externalPackages([
    {name:"@baobab-platform/experience-ui",dependencies:{"@baobab-platform/experience-tokens":"workspace:^"}},
    {name:"@baobab-platform/experience-tokens",dependencies:{}}
  ]),[]);
});

test("Node exact repository pin is enforced before install",()=>{
  let calls=0;
  assert.equal(bootstrap({manifests:[],runtime:"24.22.0",run:()=>{calls++;return {status:0};},error:()=>{}}),2);
  assert.equal(calls,0);
});
