from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas import ClusterDetailResponse, ClustersListResponse
from app.services.clusters import get_cluster_detail, list_clusters

router = APIRouter()


@router.get("/clusters", response_model=ClustersListResponse)
def read_clusters(db: Session = Depends(get_db)):
    return list_clusters(db)


@router.get("/clusters/{id}", response_model=ClusterDetailResponse)
def read_cluster(
    id: int = Path(ge=1),
    db: Session = Depends(get_db),
):
    return get_cluster_detail(db, id)
