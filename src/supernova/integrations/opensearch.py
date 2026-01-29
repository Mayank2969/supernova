"""OpenSearch integration for evaluation reports and document search."""

import logging
from typing import Optional, Any
from dataclasses import dataclass, field
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class OpenSearchConfig:
    """OpenSearch connection configuration."""
    
    hosts: list[str] = field(default_factory=lambda: ["localhost:9200"])
    username: Optional[str] = None
    password: Optional[str] = None
    use_ssl: bool = False
    verify_certs: bool = True
    
    # Index settings
    evaluation_index: str = "supernova-evaluations"
    prompts_index: str = "supernova-prompts"
    
    @classmethod
    def from_url(cls, url: str) -> "OpenSearchConfig":
        """Parse OpenSearch URL into config."""
        from urllib.parse import urlparse
        parsed = urlparse(url)
        
        host = f"{parsed.hostname}:{parsed.port or 9200}"
        
        return cls(
            hosts=[host],
            username=parsed.username,
            password=parsed.password,
            use_ssl=parsed.scheme == "https",
        )


@dataclass
class EvaluationDocument:
    """Evaluation report document for OpenSearch."""
    
    id: Optional[str] = None
    session_id: str = ""
    prompt_id: str = ""
    
    # Original and enhanced prompts
    original_prompt: str = ""
    enhanced_prompt: str = ""
    cross_session_enhanced_prompt: str = ""  # Enhanced with cross-session context
    cross_session_score: float = 0.0         # Score for cross-session version
    cross_session_context_count: int = 0     # Number of memories used from other sessions
    
    # Scores
    score_original: float = 0.0
    score_enhanced: float = 0.0
    improvement_delta: float = 0.0
    
    # Category scores
    categories: dict[str, float] = field(default_factory=dict)
    
    # Recommendations and metadata
    recommendations: list[str] = field(default_factory=list)
    best_practices_applied: list[str] = field(default_factory=list)
    verdict: str = "unchanged"  # improved | unchanged | degraded
    
    # Judgement metadata
    judgement_type: str = "standalone"  # standalone | session
    key_improvements: list[str] = field(default_factory=list)
    
    # Session efficiency metrics (only for judgement_type="session")
    prompt_count: int = 0  # Number of prompts in session
    estimated_iterations_saved: int = 0  # Iterations saved with better prompts
    estimated_cost_savings_usd: float = 0.0  # Estimated $ saved
    cost_savings_reasoning: str = ""  # LLM's explanation of calculation
    cost_savings_confidence: str = ""  # low | medium | high
    
    # Timestamps
    created_at: datetime = field(default_factory=datetime.utcnow)
    
    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for indexing."""
        return {
            "session_id": self.session_id,
            "prompt_id": self.prompt_id,
            "original_prompt": self.original_prompt,
            "enhanced_prompt": self.enhanced_prompt,
            "cross_session_enhanced_prompt": self.cross_session_enhanced_prompt,
            "cross_session_score": self.cross_session_score,
            "cross_session_context_count": self.cross_session_context_count,
            "score_original": self.score_original,
            "score_enhanced": self.score_enhanced,
            "improvement_delta": self.improvement_delta,
            "categories": self.categories,
            "recommendations": self.recommendations,
            "best_practices_applied": self.best_practices_applied,
            "verdict": self.verdict,
            "judgement_type": self.judgement_type,
            "key_improvements": self.key_improvements,
            "prompt_count": self.prompt_count,
            "estimated_iterations_saved": self.estimated_iterations_saved,
            "estimated_cost_savings_usd": self.estimated_cost_savings_usd,
            "cost_savings_reasoning": self.cost_savings_reasoning,
            "cost_savings_confidence": self.cost_savings_confidence,
            "created_at": self.created_at.isoformat(),
        }


class OpenSearchClient:
    """
    OpenSearch client for storing and querying evaluation documents.
    
    Uses opensearch-py for async operations.
    """
    
    def __init__(self, config: OpenSearchConfig):
        self._config = config
        self._client = None
    
    async def connect(self) -> None:
        """Initialize OpenSearch client."""
        try:
            from opensearchpy import AsyncOpenSearch
            
            auth = None
            if self._config.username and self._config.password:
                auth = (self._config.username, self._config.password)
            
            self._client = AsyncOpenSearch(
                hosts=self._config.hosts,
                http_auth=auth,
                use_ssl=self._config.use_ssl,
                verify_certs=self._config.verify_certs,
            )
            
            # Verify connection
            info = await self._client.info()
            logger.info(f"Connected to OpenSearch: {info['version']['distribution']} {info['version']['number']}")
            
        except ImportError:
            raise ImportError(
                "opensearch-py is required for OpenSearch integration. "
                "Install with: pip install opensearch-py"
            )
    
    async def disconnect(self) -> None:
        """Close OpenSearch client."""
        if self._client:
            await self._client.close()
            self._client = None
            logger.info("Disconnected from OpenSearch")
    
    async def ensure_indices(self) -> None:
        """Create required indices if they don't exist."""
        # Evaluation index mapping
        evaluation_mapping = {
            "mappings": {
                "properties": {
                    "session_id": {"type": "keyword"},
                    "prompt_id": {"type": "keyword"},
                    "original_prompt": {"type": "text", "analyzer": "standard"},
                    "enhanced_prompt": {"type": "text", "analyzer": "standard"},
                    "cross_session_enhanced_prompt": {"type": "text", "analyzer": "standard"},
                    "cross_session_score": {"type": "float"},
                    "cross_session_context_count": {"type": "integer"},
                    "score_original": {"type": "float"},
                    "score_enhanced": {"type": "float"},
                    "improvement_delta": {"type": "float"},
                    "categories": {"type": "object"},
                    "recommendations": {"type": "text"},
                    "best_practices_applied": {"type": "keyword"},
                    "verdict": {"type": "keyword"},
                    "judgement_type": {"type": "keyword"},
                    "key_improvements": {"type": "text"},
                    "prompt_count": {"type": "integer"},
                    "estimated_iterations_saved": {"type": "integer"},
                    "estimated_cost_savings_usd": {"type": "float"},
                    "created_at": {"type": "date"},
                }
            },
            "settings": {
                "number_of_shards": 1,
                "number_of_replicas": 0,
            }
        }
        
        # Create evaluation index
        if not await self._client.indices.exists(index=self._config.evaluation_index):
            await self._client.indices.create(
                index=self._config.evaluation_index,
                body=evaluation_mapping,
            )
            logger.info(f"Created index: {self._config.evaluation_index}")
        
        # Prompts index for enhanced prompt storage
        prompts_mapping = {
            "mappings": {
                "properties": {
                    "session_id": {"type": "keyword"},
                    "original_prompt": {"type": "text"},
                    "enhanced_prompt": {"type": "text"},
                    "embedding": {
                        "type": "knn_vector",
                        "dimension": 768,  # Adjust based on embedding model
                        "method": {
                            "name": "hnsw",
                            "space_type": "cosinesimil",
                            "engine": "nmslib",
                        }
                    },
                    "created_at": {"type": "date"},
                }
            },
            "settings": {
                "number_of_shards": 1,
                "number_of_replicas": 0,
                "index.knn": True,
            }
        }
        
        if not await self._client.indices.exists(index=self._config.prompts_index):
            await self._client.indices.create(
                index=self._config.prompts_index,
                body=prompts_mapping,
            )
            logger.info(f"Created index: {self._config.prompts_index}")
    
    async def index_evaluation(self, doc: EvaluationDocument) -> str:
        """
        Index an evaluation document.
        
        Returns:
            str: Document ID.
        """
        result = await self._client.index(
            index=self._config.evaluation_index,
            body=doc.to_dict(),
            id=doc.id,
            refresh=True,
        )
        return result["_id"]
    
    async def index_batch(self, docs: list[EvaluationDocument]) -> int:
        """
        Bulk index evaluation documents.
        
        Returns:
            int: Number of documents indexed.
        """
        if not docs:
            return 0
        
        from opensearchpy.helpers import async_bulk
        
        actions = [
            {
                "_index": self._config.evaluation_index,
                "_id": doc.id,
                "_source": doc.to_dict(),
            }
            for doc in docs
        ]
        
        success, _ = await async_bulk(self._client, actions, refresh=True)
        logger.debug(f"Indexed {success} evaluation documents")
        return success
    
    async def search_evaluations(
        self,
        session_id: Optional[str] = None,
        verdict: Optional[str] = None,
        min_improvement: Optional[float] = None,
        limit: int = 100,
    ) -> list[dict]:
        """
        Search evaluation documents.
        
        Args:
            session_id: Filter by session.
            verdict: Filter by verdict (improved/unchanged/degraded).
            min_improvement: Minimum improvement delta.
            limit: Max results.
            
        Returns:
            List of matching documents.
        """
        query: dict[str, Any] = {"bool": {"must": []}}
        
        if session_id:
            query["bool"]["must"].append({"term": {"session_id": session_id}})
        
        if verdict:
            query["bool"]["must"].append({"term": {"verdict": verdict}})
        
        if min_improvement is not None:
            query["bool"]["must"].append({
                "range": {"improvement_delta": {"gte": min_improvement}}
            })
        
        # Default to match_all if no filters
        if not query["bool"]["must"]:
            query = {"match_all": {}}
        
        result = await self._client.search(
            index=self._config.evaluation_index,
            body={
                "query": query,
                "size": limit,
                "sort": [{"created_at": {"order": "desc"}}],
            },
        )
        
        return [hit["_source"] for hit in result["hits"]["hits"]]
    
    async def get_evaluation(self, doc_id: str) -> Optional[dict]:
        """Get a specific evaluation document by ID."""
        try:
            result = await self._client.get(
                index=self._config.evaluation_index,
                id=doc_id,
            )
            return result["_source"]
        except Exception:
            return None
    
    async def search_similar_prompts(
        self,
        embedding: list[float],
        k: int = 5,
    ) -> list[dict]:
        """
        Search for similar prompts using vector similarity.
        
        Args:
            embedding: Query embedding vector.
            k: Number of neighbors to return.
            
        Returns:
            List of similar prompts with scores.
        """
        result = await self._client.search(
            index=self._config.prompts_index,
            body={
                "query": {
                    "knn": {
                        "embedding": {
                            "vector": embedding,
                            "k": k,
                        }
                    }
                },
                "size": k,
            },
        )
        
        return [
            {**hit["_source"], "_score": hit["_score"]}
            for hit in result["hits"]["hits"]
        ]
    
    async def __aenter__(self) -> "OpenSearchClient":
        await self.connect()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.disconnect()
